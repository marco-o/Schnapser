"""Aufgelegt (sure) Lomt and Bauern hands: recognized, and worth 100%."""

import itertools
import random

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from open_spiel.python.jax.games import schnaps as G
from open_spiel.python.scale.core import x64
from open_spiel.python.scale.envs import schnaps as schnaps_env
from schnaps_web.game import bidding
from schnaps_web.game import oracle
from schnaps_web.game import success

x64.enable_x64()

U, O, K, Z, A = range(5)


def _cards(*suits):
  """Card ids from the ranks held per suit: _cards([A, Z], [A])."""
  return tuple(s * 5 + r for s, ranks in enumerate(suits) for r in ranks)


def _hands(rows):
  hand = np.zeros((len(rows), 20), bool)
  for i, cards in enumerate(rows):
    hand[i, list(cards)] = True
  return jnp.asarray(hand)


@pytest.mark.parametrize(
    "cards,lomt,bauern",
    [
        (_cards([A, Z, K], [A, Z]), True, True),  # every higher card
        (_cards([A, Z, U], [A], [A]), True, True),  # As, Zehn and a small one
        (_cards([A, K, O, U], [A]), True, True),  # no Zehn, but 4 cards
        (_cards([A, Z], [A, Z], [A]), True, False),  # only 2 trumps
        (_cards([A], [A, Z, K, O]), True, False),  # only 1 trump
        (_cards([A, K, O], [A, Z]), False, False),  # no Zehn, 3 cards
        (_cards([A, Z, K], [A, K]), False, False),  # a gap beside the trumps
        (_cards([Z, K, O, U], [A]), False, False),  # no As
    ],
)
def test_the_listed_hands(cards, lomt, bauern):
  assert success.aufgelegt("Lomt", cards, 0, 0) == lomt
  assert success.aufgelegt("Bauern", cards, 0, 0) == bauern
  assert not success.aufgelegt("Schnapser", cards, 0, 0)


def test_bidding_and_the_button_agree_on_every_hand():
  rows = list(itertools.combinations(range(20), 5))
  for seat, trump in enumerate((0, 2, 1, 3)):
    info = {
        "hand": _hands(rows),
        "trump": jnp.full(len(rows), trump, jnp.int32),
        "seat": jnp.full(len(rows), seat, jnp.int32),
    }
    for contract, name in ((G.LOMT, "Lomt"), (G.BAUERN, "Bauern")):
      got = np.asarray(bidding.aufgelegt(info, contract))
      want = [success.aufgelegt(name, cards, trump, seat) for cards in rows]
      np.testing.assert_array_equal(got, want)


@pytest.mark.parametrize(
    "name,contract", [("Lomt", oracle.LOMT), ("Bauern", oracle.BAUERN)]
)
def test_no_deal_beats_a_sure_hand_that_leads(name, contract):
  rng = random.Random(0)
  rules = oracle.Rules(trump=0, contract=contract, declarer=0)
  for cards in itertools.combinations(range(20), 5):
    if not success.aufgelegt(name, cards, 0, 0):
      continue
    for _ in range(5):
      rest = [c for c in range(20) if c not in cards]
      rng.shuffle(rest)
      hands = tuple(
          sum(1 << c for c in h) for h in (cards, rest[:5], rest[5:10], rest[10:])
      )
      play = oracle.initial_play(hands, rules)
      assert oracle.PlaySolver(rules).value(play) > 0, (cards, hands)


def _bid_state(cards, contract=None, flecks=0):
  """The Caller's InfoState with `cards`, trump suit 0; its own `contract`
  standing with `flecks` when given."""
  env = schnaps_env.SchnapsEnv()
  rng = np.random.default_rng(0)
  s = env.init(jax.random.key(0))
  while int(s.phase) != G.PHASE_BIDDING:
    a = rng.choice(np.flatnonzero(np.asarray(env.legal_mask(s))))
    s = env.step(s, jnp.int32(a), jax.random.key(1))
  info = jax.tree.map(lambda x: jnp.asarray(x)[None], env.info_state(s, env.actor(s)))
  info = dict(info, hand=_hands([cards]), trump=jnp.asarray([0], jnp.int32))
  if contract is not None:
    for k, v in {
        "contract": contract, "declarer": int(info["seat"][0]), "flecks": flecks,
        "any_call": True,
    }.items():
      info[k] = jnp.full_like(info[k], v)
  legal = jnp.arange(bidding.NUM_ACTIONS)[None] >= bidding.PASS
  return info, legal


def _estimate(info, legal):
  """With the site's tables, and a network that thinks every deal lost."""
  points = jnp.asarray(G.CONTRACT_POINTS, jnp.float32)
  value_fn = lambda after, c: jnp.broadcast_to(-points[c], after["seat"].shape)
  return bidding.estimate(
      info, legal, value_fn, bidding.load_played_table(),
      lomt_trump=bidding.load_lomt_trump_table(),
  )


def test_calling_a_sure_hand_is_worth_the_full_stake():
  est = _estimate(*_bid_state(_cards([A, Z, U], [A], [A])))
  for contract in (G.LOMT, G.BAUERN):
    a = bidding.call_action(contract)
    assert float(est.p_success[0, a]) == 1.0
    assert float(est.value[0, a]) == G.CONTRACT_POINTS[contract]
  assert float(est.p_success[0, bidding.call_action(G.SCHNAPSER)]) < 1.0


@pytest.mark.parametrize("seat", [1, 3])
def test_a_bauern_against_the_caller_keeps_the_tables(seat):
  info, legal = _bid_state(_cards([A, Z, U], [A], [A]))
  est = _estimate(dict(info, seat=jnp.full_like(info["seat"], seat)), legal)
  assert float(est.p_success[0, bidding.call_action(G.BAUERN)]) < 1.0
  assert float(est.p_success[0, bidding.call_action(G.LOMT)]) == 1.0


def test_a_hand_with_a_gap_keeps_its_estimate():
  est = _estimate(*_bid_state(_cards([A, K, O], [A, Z])))
  for contract in (G.LOMT, G.BAUERN):
    assert float(est.p_success[0, bidding.call_action(contract)]) < 1.0


@pytest.mark.parametrize("contract", [G.LOMT, G.BAUERN])
def test_a_flecked_sure_contract_of_ones_own(contract):
  info, legal = _bid_state(_cards([A, Z, U], [A], [A]), contract, flecks=1)
  est = _estimate(info, legal)
  stake = 2 * G.CONTRACT_POINTS[contract]
  assert float(est.value[0, bidding.PASS]) == stake
  assert float(est.value[0, bidding.FLECK]) == 2 * stake
  assert float(est.p_success[0, bidding.PASS]) == 1.0
  # The partner's contract is not judged by this hand.
  other = dict(info, declarer=(info["declarer"] + 2) % 4)
  assert float(_estimate(other, legal).p_success[0, bidding.PASS]) < 1.0


def test_the_bid_button_shows_a_sure_hand_as_certain():
  cards = _cards([A, Z, U], [A], [A])
  for seat in range(4):
    assert success.chance("Lomt", cards, 0, seat) == 1.0
    assert (success.chance("Bauern", cards, 0, seat) == 1.0) == (seat in (0, 2))
  assert success.chance("Bauern", cards, 1, 0) != 1.0  # one trump only
