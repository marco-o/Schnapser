"""schnaps_web.game.bidding: the Lomt estimate shifted by the trump suit."""

import importlib.util
import os

import jax
import jax.numpy as jnp
import numpy as np
import pytest

from open_spiel.python.jax.games import schnaps as G
from open_spiel.python.scale.core import x64
from open_spiel.python.scale.envs import schnaps as schnaps_env
from schnaps_web.game import bidding

x64.enable_x64()

LOMT = bidding.call_action(G.LOMT)


def _script():
  path = os.path.join(
      os.path.dirname(__file__), "..", "..", "scripts", "build_lomt_trump_table.py"
  )
  spec = importlib.util.spec_from_file_location("build_lomt_trump_table", path)
  mod = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(mod)
  return mod


def _info(seat, trump, cards):
  hand = np.zeros((1, 20), bool)
  hand[0, list(cards)] = True
  return {
      "seat": jnp.asarray([seat], jnp.int32),
      "trump": jnp.asarray([trump], jnp.int32),
      "hand": jnp.asarray(hand),
  }


def test_keys_match_the_build_script():
  script = _script()
  rng = np.random.default_rng(0)
  for _ in range(300):
    cards = rng.choice(20, 5, replace=False).tolist()
    trump, seat = int(rng.integers(4)), int(rng.integers(4))
    plain, rel, pos = script.cell_of(seat, script.masks_of(cards), trump)
    key = bidding.lomt_trump_keys(_info(seat, trump, cards))
    assert int(key[0]) == plain * 16 + rel * 4 + pos


def test_the_site_table_loads():
  table = bidding.load_lomt_trump_table()
  assert table is not None, "game/lomt_trump.json is missing (scripts/build_lomt_trump_table.py)"
  assert table.keys.size > 0 and np.all(np.diff(table.keys) > 0)
  assert np.all(table.shift != 0)


def _first_bid(seed):
  env = schnaps_env.SchnapsEnv()
  rng = np.random.default_rng(seed)
  s = env.init(jax.random.key(seed))
  while int(s.phase) != G.PHASE_BIDDING:
    a = rng.choice(np.flatnonzero(np.asarray(env.legal_mask(s))))
    s = env.step(s, jnp.int32(a), jax.random.key(seed + 1000))
  info = jax.tree.map(lambda x: jnp.asarray(x)[None], env.info_state(s, env.actor(s)))
  return info, jnp.asarray(env.legal_mask(s))[None]


def _const(values):
  return lambda info, contract: jnp.full(
      info["seat"].shape, jnp.asarray(values, jnp.float32)[contract]
  )


#: AZ of Herz, A of Caro, ZK of Pik: the gap suit is Pik (suit 2).
GAP_HAND = (4, 3, 9, 13, 12)


@pytest.mark.parametrize("seat,direction", [(2, 1), (1, -1), (3, -1)])
def test_a_gap_in_the_trump_suit_follows_who_named_it(seat, direction):
  info, legal = _first_bid(3)
  hand = np.zeros((1, 20), bool)
  hand[0, list(GAP_HAND)] = True
  info = dict(
      info,
      seat=jnp.asarray([seat], jnp.int32),
      trump=jnp.asarray([2], jnp.int32),
      hand=jnp.asarray(hand),
  )
  legal = legal.at[0, LOMT].set(True)
  values = [0.0, 0.0, -4.5, 0.0]  # Lomt: p = 0.25
  table = bidding.load_lomt_trump_table()
  plain_est = bidding.estimate(info, legal, _const(values))
  est = bidding.estimate(info, legal, _const(values), lomt_trump=table)
  delta = float(est.value[0, LOMT] - plain_est.value[0, LOMT])
  assert delta * direction > 1.0  # a clear move, in the right direction
  assert -9.0 <= float(est.value[0, LOMT]) <= 9.0
  other = np.arange(bidding.NUM_ACTIONS) != LOMT
  np.testing.assert_allclose(
      np.asarray(est.value)[0, other], np.asarray(plain_est.value)[0, other]
  )


def test_no_shift_for_a_key_the_table_lacks():
  info = _info(1, 0, GAP_HAND)
  table = bidding.LomtTrumpTable([1], [0.5])
  v = jnp.asarray([-4.5], jnp.float32)
  out = bidding._lomt_trump_adjust(v, info, table, 9.0)
  assert float(out[0]) == pytest.approx(-4.5)
  key = int(bidding.lomt_trump_keys(info)[0])
  out = bidding._lomt_trump_adjust(v, info, bidding.LomtTrumpTable([key], [np.log(3.0)]), 9.0)
  assert float(out[0]) == pytest.approx(0.0, abs=1e-5)  # odds 1/3 -> 1: p 0.5
