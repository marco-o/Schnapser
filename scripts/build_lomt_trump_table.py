"""Writes the Lomt trump table the bidders read (game/lomt_trump.json).

  python3 scripts/build_lomt_trump_table.py [N_DEALS] [--rows rows.json]
      [--save-rows rows.json]

Lomt is played without trump, but the trump the Caller (seat 0) named from
its first three cards says where the cards are: the Caller is likely long
and high in that suit. A declarer with a gap in that suit (AU, AK, a lone
Z...) loses far more often when an opponent named it, and wins far more
often when its partner did: the partner, void in the suit the declarer
leads, throws away its high cards of the trump suit, which then never beat
the declarer's gap card. The Lomt network trained on forced deals with an
independent trump, and the played table keys Lomt by plain class, so
neither knows this (bidding.py, "Lomt and the trump suit").

Method. N_DEALS random deals (default 1,000,000). The Caller names trump by
Elena's rule (the suit of its first three cards with the most card points,
ties at random). Every seat holding an As (the hard rule) is solved as a
Lomt declarer with all cards seen (game/oracle.py PlaySolver). A cell is
(plain class, who named trump: the declarer / its partner / an opponent,
the trump suit's position among the hand's masks sorted descending, equal
masks counting as the first). Its shift is

  logit(p_cell) - logit(p_class),  p_cell = (wins + K p_class) / (n + K)

with K = SHRINK deals of the class rate, p clipped to [EPS, 1 - EPS]. The
bidder adds the shift to the logit of its own Lomt chance. Double-dummy
rates are higher than real ones; the logit shift carries the relative effect
only. Cells with |shift| < MIN_SHIFT are left out.

Writes server/schnaps_web/game/lomt_trump.json:
  {"schema": "schnaps-lomt-trump/1", "keys": [...], "shift": [...],
   "source": {...}}
with key = plain * 16 + relation * 4 + position (relation 0 the declarer
named trump, 1 its partner, 2 an opponent), keys ascending.

Plain Python, no dependencies (multiprocessing for the solves).
"""

import collections
import importlib.util
import json
import math
import multiprocessing as mp
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.join(HERE, "..", "server", "schnaps_web", "game")
OUT = os.path.join(GAME, "lomt_trump.json")
SCHEMA = "schnaps-lomt-trump/1"
SHRINK = 50.0
EPS = 0.005
MIN_SHIFT = 0.01
POINTS = (2, 3, 4, 10, 11)


def _oracle():
  spec = importlib.util.spec_from_file_location(
      "schnaps_oracle", os.path.join(GAME, "oracle.py")
  )
  mod = importlib.util.module_from_spec(spec)
  sys.modules["schnaps_oracle"] = mod
  spec.loader.exec_module(mod)
  return mod


def masks_of(hand):
  m = [0] * 4
  for c in hand:
    m[c // 5] |= 1 << (c % 5)
  return m


def trump_of(first3, rng):
  """Elena's trump: the suit with the most card points, ties at random."""
  s = [0] * 4
  for c in first3:
    s[c // 5] += POINTS[c % 5]
  best = max(s)
  return rng.choice([i for i in range(4) if s[i] == best])


def _work(args):
  seed, n = args
  orc = _oracle()
  rng = random.Random(seed)
  deck = list(range(20))
  rows = []
  for _ in range(n):
    rng.shuffle(deck)
    trump = trump_of(deck[:3], rng)
    hands = [deck[i * 5:(i + 1) * 5] for i in range(4)]
    bits = tuple(sum(1 << c for c in h) for h in hands)
    for seat in range(4):
      m = masks_of(hands[seat])
      if not any(x & 16 for x in m):
        continue
      rules = orc.Rules(trump=trump, contract=orc.LOMT, declarer=seat)
      v = orc.PlaySolver(rules).value(orc.initial_play(bits, rules))
      made = v > 0 if seat % 2 == 0 else v < 0
      rows.append((seat, m, trump, bool(made)))
  return rows


def simulate(n_deals, chunks=200):
  with mp.Pool() as pool:
    parts = pool.map(_work, [(i, n_deals // chunks) for i in range(chunks)])
  return [r for p in parts for r in p]


def cell_of(seat, m, trump):
  """(plain key, relation, position) as bidding.py computes them."""
  srt = sorted(m, reverse=True)
  plain = 0
  for x in srt:
    plain = plain * 32 + x
  rel = 0 if seat == 0 else (1 if seat == 2 else 2)
  pos = sum(1 for x in m if x > m[trump])
  return plain, rel, pos


def logit(p):
  p = min(max(p, EPS), 1.0 - EPS)
  return math.log(p / (1.0 - p))


def build(rows):
  cls = collections.defaultdict(lambda: [0, 0])
  cells = collections.defaultdict(lambda: [0, 0])
  for seat, m, trump, made in rows:
    plain, rel, pos = cell_of(seat, m, trump)
    cls[plain][0] += 1
    cls[plain][1] += made
    cells[(plain, rel, pos)][0] += 1
    cells[(plain, rel, pos)][1] += made
  out = {}
  for (plain, rel, pos), (n, w) in cells.items():
    cn, cw = cls[plain]
    pc = cw / cn
    if pc <= 0.0 or pc >= 1.0:
      continue
    p = (w + SHRINK * pc) / (n + SHRINK)
    shift = logit(p) - logit(pc)
    if abs(shift) >= MIN_SHIFT:
      out[plain * 16 + rel * 4 + pos] = round(shift, 3)
  keys = sorted(out)
  return keys, [out[k] for k in keys]


def main(argv):
  rows_in = rows_out = None
  n_deals = 1_000_000
  args = list(argv)
  while args:
    a = args.pop(0)
    if a == "--rows":
      rows_in = args.pop(0)
    elif a == "--save-rows":
      rows_out = args.pop(0)
    else:
      n_deals = int(a)
  if rows_in:
    with open(rows_in) as f:
      rows = json.load(f)
  else:
    t = time.time()
    rows = simulate(n_deals)
    print(f"simulated {n_deals} deals in {time.time() - t:.0f}s")
    if rows_out:
      with open(rows_out, "w") as f:
        json.dump(rows, f)
  keys, shift = build(rows)
  data = {
      "schema": SCHEMA,
      "keys": keys,
      "shift": shift,
      "source": {
          "deals": n_deals,
          "hands": len(rows),
          "made": sum(r[3] for r in rows),
          "trump_rule": "elena",
          "solver": "oracle double dummy",
          "shrink": SHRINK,
          "built": time.strftime("%Y-%m-%d %H:%M:%S"),
      },
  }
  with open(OUT, "w") as f:
    json.dump(data, f, separators=(",", ":"))
  print(f"{len(keys)} cells; wrote {os.path.normpath(OUT)}")


if __name__ == "__main__":
  main(sys.argv[1:])
