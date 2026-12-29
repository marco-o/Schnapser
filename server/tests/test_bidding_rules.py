"""schnaps_web.game.bidding.allowed_bids: the bots' hard bidding rules."""

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from schnaps_web.game import bidding

PASS, FLECK = bidding.PASS, bidding.FLECK
SCHNAPSER = bidding.call_action(1)
LOMT = bidding.call_action(2)
BAUERN = bidding.call_action(3)
AS = 4  # rank Unter..As = 0..4; card = suit * 5 + rank


def _info(seat, trump, cards, declarer=0, contract=0, flecks=0, need=None):
  hand = np.zeros((1, 20), bool)
  hand[0, list(cards)] = True
  info = {
      "seat": jnp.asarray([seat], jnp.int32),
      "declarer": jnp.asarray([declarer], jnp.int32),
      "trump": jnp.asarray([trump], jnp.int32),
      "hand": jnp.asarray(hand),
      "contract": jnp.asarray([contract], jnp.int32),
      "flecks": jnp.asarray([flecks], jnp.int32),
  }
  if need is not None:  # (seats 0/2, seats 1/3)
    info["set_need"] = jnp.asarray([need], jnp.int32)
  return info


def _legal(*actions):
  m = np.zeros((1, bidding.NUM_ACTIONS), bool)
  m[0, list(actions)] = True
  return jnp.asarray(m)


ALL = _legal(PASS, FLECK, SCHNAPSER, LOMT, BAUERN)
#: Herz trump (suit 0): the trump As, Zehn, Koenig, Ober and the Caro As.
WITH_AS = (0 * 5 + AS, 3, 2, 1, 1 * 5 + AS)
#: The same, with the Unter instead of the trump As.
WITHOUT_AS = (0, 3, 2, 1, 1 * 5 + AS)


@pytest.mark.parametrize("seat,ok", [(0, True), (1, False), (2, True), (3, False)])
def test_schnapser_only_over_our_own_normal_game(seat, ok):
  got = np.asarray(bidding.allowed_bids(_info(seat, 0, WITH_AS), ALL)[0])
  assert got[SCHNAPSER] == ok
  assert got[PASS] and got[FLECK] and got[LOMT] and got[BAUERN]


@pytest.mark.parametrize("trump", range(4))
def test_bauern_needs_the_trump_as(trump):
  shift = lambda cards: [((c // 5 + trump) % 4) * 5 + c % 5 for c in cards]  # noqa: E731
  with_as = bidding.allowed_bids(_info(0, trump, shift(WITH_AS)), ALL)
  without = bidding.allowed_bids(_info(0, trump, shift(WITHOUT_AS)), ALL)
  assert bool(with_as[0, BAUERN]) and not bool(without[0, BAUERN])
  # Only the Bauern goes; the As of another suit does not count.
  assert np.array_equal(
      np.asarray(without[0]), np.asarray(ALL[0]).copy() & (np.arange(39) != BAUERN)
  )


@pytest.mark.parametrize("suit", range(4))
def test_lomt_needs_an_as_of_any_suit(suit):
  one_as = (suit * 5 + AS, (suit + 1) % 4 * 5 + 3, (suit + 2) % 4 * 5 + 2, 1, 6)
  no_as = (3, 2, 1 * 5 + 3, 2 * 5 + 3, 3 * 5 + 3)  # every Zehn and more
  assert bool(bidding.allowed_bids(_info(1, 0, set(one_as)), ALL)[0, LOMT])
  without = bidding.allowed_bids(_info(1, 0, no_as), ALL)
  assert not bool(without[0, LOMT])
  assert bool(without[0, PASS]) and bool(without[0, FLECK])


def test_the_set_rule_plays_for_the_set_win():
  rule = bidding.make_rule("set_aware")
  assert rule.kwargs()["value"] == "win"
  w = bidding.set_win_table()
  np.testing.assert_allclose(w[1:, 1:] + w[1:, 1:].T, 1.0, atol=1e-9)
  assert w[3, 25] > 0.9


def test_illegal_bids_stay_illegal():
  legal = _legal(PASS)
  got = bidding.allowed_bids(_info(0, 0, WITH_AS), legal)
  assert np.array_equal(np.asarray(got), np.asarray(legal))


ZEHN = 3
#: Herz trump: a defender's hands (suit 0 = trump, suit 1 Caro, 2 Pik, 3 Kreuz).
NO_STOPPER = (0 * 5 + 0, 1 * 5 + 4, 1 * 5 + 3, 2 * 5 + 4, 3 * 5 + 4)  # 1 trump
TWO_SMALL = (0 * 5 + 0, 0 * 5 + 1, 1 * 5 + 4, 2 * 5 + 4, 3 * 5 + 4)  # Unter, Ober
TWO_WITH_ZEHN = (0 * 5 + 0, 0 * 5 + ZEHN, 1 * 5 + 4, 2 * 5 + 4, 3 * 5 + 4)
THREE = (0 * 5 + 0, 0 * 5 + 1, 0 * 5 + 2, 2 * 5 + 4, 3 * 5 + 4)
LOMT_C, BAUERN_C = 2, 3
FLECKABLE = _legal(PASS, FLECK)


def _may_fleck(seat, cards, contract, need=None, flecks=0, declarer=0):
  info = _info(seat, 0, cards, declarer=declarer, contract=contract,
               flecks=flecks, need=need)
  return bool(bidding.allowed_bids(info, FLECKABLE)[0, FLECK])


@pytest.mark.parametrize("cards", [NO_STOPPER, THREE])
def test_defenders_fleck_a_lomt_only_when_it_cannot_cost_the_set(cards):
  # Seat 1 defends against seat 0's Lomt (worth 9).
  assert not _may_fleck(1, cards, LOMT_C)  # no set known
  assert not _may_fleck(1, cards, LOMT_C, need=(10, 20))
  assert _may_fleck(1, cards, LOMT_C, need=(9, 20))
  assert _may_fleck(1, cards, LOMT_C, need=(3, 31))


def test_defenders_fleck_a_bauern_with_a_trump_stopper_or_when_set_free():
  far = (13, 20)  # the declarer's pair needs more than 12
  assert not _may_fleck(1, NO_STOPPER, BAUERN_C, need=far)
  assert not _may_fleck(1, TWO_SMALL, BAUERN_C, need=far)
  assert _may_fleck(1, TWO_WITH_ZEHN, BAUERN_C, need=far)
  assert _may_fleck(1, THREE, BAUERN_C, need=far)
  assert _may_fleck(1, THREE, BAUERN_C)  # no set known: the trumps still count
  assert _may_fleck(1, NO_STOPPER, BAUERN_C, need=(12, 20))


def test_the_declarers_pair_and_other_contracts_are_left_to_the_rule():
  far = (31, 31)
  for seat in (0, 2):  # the declarer and its partner flecking back
    assert _may_fleck(seat, NO_STOPPER, LOMT_C, need=far, flecks=1)
    assert _may_fleck(seat, NO_STOPPER, BAUERN_C, need=far, flecks=1)
  assert _may_fleck(1, NO_STOPPER, 0, need=far)  # Normal game
  assert _may_fleck(1, NO_STOPPER, 1, need=far)  # Schnapser
  # The declarer on seat 1: seats 0 and 2 defend.
  assert not _may_fleck(0, NO_STOPPER, LOMT_C, need=(31, 31), declarer=1)
  assert _may_fleck(0, NO_STOPPER, LOMT_C, need=(31, 9), declarer=1)


def _normal_info(seat, flecks, last_actor):
  return {
      "seat": jnp.asarray([seat], jnp.int32),
      "flecks": jnp.asarray([flecks], jnp.int32),
      "last_actor": jnp.asarray([last_actor], jnp.int32),
  }


def test_a_normal_fleck_is_judged_per_single_deal():
  rule = bidding.make_rule("set_aware", {"refleck_shift": 0.0, "refleck_scale": 1.0})
  per = lambda *a: float(rule.normal_per_deal(_normal_info(*a[:3]), jnp.asarray([a[3]]))[0])  # noqa: E731
  assert per(1, 0, 0, 1.6) == pytest.approx(1.6)
  # After the other pair's fleck, the doubled 1.6 is 0.8 per deal (it used
  # to pass the 1.5 bar).
  assert per(0, 1, 1, 1.6) == pytest.approx(0.8)


def test_a_fleck_back_judges_the_corrected_estimate():
  rule = bidding.make_rule("set_aware", {"refleck_shift": -2.0, "refleck_scale": 0.5})
  v = jnp.asarray([4.0])  # 2 per single deal, after one fleck
  # The other pair (seat 1) flecked: -2 + 0.5 * 2 = -1.
  assert float(rule.normal_per_deal(_normal_info(0, 1, 1), v)[0]) == pytest.approx(-1.0)
  # Partner's fleck (seat 2, same pair) is not corrected.
  assert float(rule.normal_per_deal(_normal_info(0, 1, 2), v)[0]) == pytest.approx(2.0)
  assert rule.kwargs()["refleck_shift"] == -2.0


def test_the_bots_rule_never_flecks_back_on_a_middling_normal_game():
  rule = bidding.make_rule("set_aware")
  info = _normal_info(0, 1, 1)
  for single in (0.5, 1.5, 2.5):
    got = float(rule.normal_per_deal(info, jnp.asarray([2.0 * single]))[0])
    assert got < rule.normal_fleck_min


def test_the_smooth_set_win_function():
  w = bidding.set_win_smooth()
  inner = w[1:, 1:]
  np.testing.assert_allclose(np.diag(inner), 0.5)
  np.testing.assert_allclose(inner + inner.T, 1.0, atol=1e-12)
  assert np.all((inner > 0) & (inner < 1))
  assert np.all(w[0, 1:] == 1) and np.all(w[1:, 0] == 0)
  # The fitted curve (SET_WIN_K, SET_WIN_G): a few of its values.
  assert w[20, 31] == pytest.approx(0.79, abs=0.01)
  assert w[9, 12] == pytest.approx(0.62, abs=0.01)
  assert w[31, 20] == pytest.approx(0.21, abs=0.01)
  # Fewer points needed is better, against any score of the other pair.
  assert np.all(np.diff(inner, axis=0) < 0) and np.all(np.diff(inner, axis=1) > 0)


def _call_ctx(our_need, their_need, q_lomt):
  """A first bid: pass on the Normal game (worth 0) or call a Lomt that our
  side makes with chance q_lomt."""
  nan = jnp.nan
  value = np.full((1, bidding.NUM_ACTIONS), -np.inf, np.float32)
  stake = np.zeros((1, bidding.NUM_ACTIONS), np.float32)
  p = np.full((1, bidding.NUM_ACTIONS), nan, np.float32)
  mine = np.zeros((1, bidding.NUM_ACTIONS), bool)
  value[0, PASS] = 0.0
  value[0, LOMT] = 9.0 * (2 * q_lomt - 1)
  stake[0, LOMT] = 9.0
  p[0, LOMT] = q_lomt
  mine[0, PASS] = mine[0, LOMT] = True
  est = bidding.BidEstimates(
      jnp.asarray(value), jnp.asarray(stake), jnp.asarray(p), jnp.asarray(mine)
  )
  info = {
      "seat": jnp.asarray([0], jnp.int32),
      "flecks": jnp.asarray([0], jnp.int32),
      "last_actor": jnp.asarray([0], jnp.int32),
  }
  return bidding.BidContext(
      info=info,
      legal=_legal(PASS, LOMT),
      estimates=est,
      set=bidding.SetContext(
          known=jnp.asarray([True]),
          our_need=jnp.asarray([our_need], jnp.int32),
          their_need=jnp.asarray([their_need], jnp.int32),
      ),
  )


def test_a_call_the_other_pair_may_fleck_for_free_risks_double():
  rule = bidding.make_rule("set_aware")
  naive = bidding.make_rule("set_aware", {"free_fleck": False})
  assert rule.kwargs()["free_fleck"] and rule.kwargs()["table"] == "smooth"
  w = bidding.set_win_smooth()
  ctx = _call_ctx(our_need=9, their_need=20, q_lomt=0.6)
  got = float(rule.win_value(ctx)[0, LOMT])
  assert got == pytest.approx(0.6 + 0.4 * w[9, 2], abs=1e-6)  # loses 18
  assert float(naive.win_value(ctx)[0, LOMT]) == pytest.approx(0.6 + 0.4 * w[9, 11], abs=1e-6)
  # Needing more than the Lomt is worth, nobody flecks for free.
  ctx = _call_ctx(our_need=12, their_need=20, q_lomt=0.6)
  assert float(rule.win_value(ctx)[0, LOMT]) == pytest.approx(
      float(naive.win_value(ctx)[0, LOMT]), abs=1e-6
  )


def test_the_expected_free_fleck_can_turn_a_call_into_a_pass():
  rule = bidding.make_rule("set_aware")
  naive = bidding.make_rule("set_aware", {"free_fleck": False})
  key = jax.random.key(0)
  # 9 to go against 12: the Lomt at 50% wins the set or (flecked) hands them
  # 18 and the set; passing keeps a fair Normal game.
  ctx = _call_ctx(our_need=9, their_need=12, q_lomt=0.5)
  assert int(naive.choose(ctx, key)[0]) == LOMT
  assert int(rule.choose(ctx, key)[0]) == PASS
