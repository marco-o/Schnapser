"""How good is a bot's Normal-game estimate when the other pair has flecked?

  scripts/run_py.sh ../scripts/fleck_calibration.py [--deals 16384] [--model basic_player]

The bidder judges a fleck from its own hand only (bidding.py: the value
networks never saw flecks). When the other pair flecks first, that says
their hands are good, which the estimate ignores. This measures it: random
deals, the bot bids and plays all four seats as at the site, and at every
bid where a fleck is legal in a Normal game it records

  seat, flecks so far, whether the other pair made the last fleck,
  v: the bot's estimate for its pair, per single deal (bid_value of pass
     divided by 2^flecks), and the action it chose.

When the deal ends as a Normal game, r is what the bidder's pair actually
won per single deal (returns / 2^flecks: +-1, 2 or 3). Flecking does not
change how the cards are played, so r is the outcome whether or not the
bidder flecked.

Prints E[r] per band of v for first flecks (nobody flecked yet) and for
flecks back (the other pair flecked), and a least-squares line r ~ a + b v
for each; writes the rows to data/fleck_calibration.npz (adds to it).
"""

import argparse
import os
import time

import jax
import jax.numpy as jnp
import numpy as np

from open_spiel.python.jax.games import schnaps as G
from open_spiel.python.scale.ckpt import artifact
from open_spiel.python.scale.core import types
from open_spiel.python.scale.core import x64
from open_spiel.python.scale.envs import schnaps as schnaps_env

from schnaps_web.game import player as _site_player  # registers the arch  # noqa: F401
from schnaps_web.game import player_one as _site_player_one  # noqa: F401

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(SITE, "data", "fleck_calibration.npz")
#: Trump, every bid the game allows, the cards.
MAX_STEPS = schnaps_env.decisions_bound(G.DEFAULT_MAX_FLECKS)
FIELDS = ("seat", "flecks", "theirs", "v", "action", "r", "deal")


def make_step(policy, params, env):
  vinfo = jax.vmap(env.info_state)
  vlegal = jax.vmap(env.legal_mask)
  vactor = jax.vmap(env.actor)
  vterm = jax.vmap(env.terminal)
  vstep = jax.vmap(env.step)

  def step(s, key):
    b = s.phase.shape[0]
    seats = jnp.maximum(vactor(s), 0)
    legal = vlegal(s)
    info = vinfo(s, seats)
    st = types.SeatStep(
        info=info,
        legal_mask=legal,
        seat=seats,
        to_move=seats,
        new_hand=jnp.zeros((b,), jnp.bool_),
        new_match=jnp.zeros((b,), jnp.bool_),
        last_action=jnp.full((b,), types.NO_ACTION, jnp.int32),
        last_actor=jnp.full((b,), types.NO_ACTOR, jnp.int32),
    )
    carry = policy.init_carry(params, b, seats, key)
    out = policy.evaluate(params, carry, st, key)
    a = jnp.argmax(jnp.where(legal, out.logits, -jnp.inf), axis=-1).astype(jnp.int32)
    done = vterm(s)
    flecks = s.flecks.astype(jnp.int32)
    point = (
        ~done
        & (s.phase == G.PHASE_BIDDING)
        & (s.contract == G.NORMAL)
        & legal[:, G.FLECK_ACTION]
    )
    v = out.aux["bid_value"][:, G.PASS_ACTION] / (2.0 ** flecks)
    theirs = (flecks > 0) & (s.last_actor.astype(jnp.int32) % 2 != seats % 2)
    nxt = vstep(s, jnp.where(done, 0, a), jax.random.split(key, b))
    keep = lambda x, y: jnp.where(done.reshape((b,) + (1,) * (x.ndim - 1)), x, y)  # noqa: E731
    s = jax.tree.map(keep, s, nxt)
    return s, (point, seats, flecks, theirs, v, a)

  return jax.jit(step), jax.jit(jax.vmap(env.init)), jax.jit(lambda s: (
      vterm(s), jax.vmap(env.returns)(s)))


def run_batch(step, init, final, batch, key, deal0):
  k = jax.random.split(key, batch + 1)
  s = init(k[1:])
  rows = []
  for i in range(MAX_STEPS):
    s, rec = step(s, jax.random.fold_in(k[0], i))
    point, seats, flecks, theirs, v, a = map(np.asarray, rec)
    for j in np.nonzero(point)[0]:
      rows.append((j, seats[j], flecks[j], theirs[j], v[j], a[j]))
    if i >= 20 and bool(np.asarray(final(s)[0]).all()):
      break
  term, ret = map(np.asarray, final(s))
  assert term.all(), "a deal did not finish"
  contract = np.asarray(s.contract)
  fl = np.asarray(s.flecks).astype(np.int64)
  out = []
  for j, seat, f, th, v, a in rows:
    if contract[j] != G.NORMAL:
      continue  # someone called later: not a Normal game
    r = ret[j, seat] / (2.0 ** fl[j])
    out.append((seat, f, th, v, a, r, deal0 + j))
  return out


def report(data):
  for name, sel in (
      ("first flecks (nobody flecked yet)", data["flecks"] == 0),
      ("flecks back (the other pair flecked)", data["theirs"].astype(bool)),
  ):
    v, r = data["v"][sel], data["r"][sel]
    print(f"\n{name}: {sel.sum()} decisions")
    if len(v) < 10:
      continue
    edges = [-9, 0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 9]
    print("   v band      n    mean v   E[r]   P(win)")
    for lo, hi in zip(edges, edges[1:]):
      m = (v >= lo) & (v < hi)
      if m.sum():
        print(f"  [{lo:4.1f},{hi:4.1f})  {m.sum():5d}  {v[m].mean():6.2f}  "
              f"{r[m].mean():6.2f}  {(r[m] > 0).mean():6.2f}")
    b, a = np.polyfit(v, r, 1)
    print(f"  r ~ {a:.3f} + {b:.3f} v")


def main():
  p = argparse.ArgumentParser()
  p.add_argument("--deals", type=int, default=16384)
  p.add_argument("--batch", type=int, default=256)
  p.add_argument("--model", default="basic_player")
  p.add_argument("--seed", type=int, default=None)
  p.add_argument("--out", default=OUT)
  p.add_argument("--report-only", action="store_true")
  a = p.parse_args()

  old = dict(np.load(a.out)) if os.path.exists(a.out) else None
  if a.report_only:
    report(old)
    return
  x64.enable_x64()
  art = artifact.load_artifact(os.path.join(SITE, "models", a.model), 0)
  env = schnaps_env.SchnapsEnv()
  step, init, final = make_step(art.policy, art.params, env)
  deal0 = 0 if old is None else int(old["deal"].max()) + 1
  seed = deal0 if a.seed is None else a.seed
  rows, t0, done = [], time.time(), 0
  key = jax.random.key(seed)
  while done < a.deals:
    key, sub = jax.random.split(key)
    rows += run_batch(step, init, final, a.batch, sub, deal0 + done)
    done += a.batch
    new = {f: np.asarray([r[i] for r in rows]) for i, f in enumerate(FIELDS)}
    data = new if old is None else {f: np.concatenate([old[f], new[f]]) for f in FIELDS}
    tmp = a.out + ".tmp.npz"
    np.savez(tmp, **data)
    os.replace(tmp, a.out)
    print(f"{done} deals, {len(rows)} decisions, {time.time() - t0:.0f}s", flush=True)
  report(data)


if __name__ == "__main__":
  main()
