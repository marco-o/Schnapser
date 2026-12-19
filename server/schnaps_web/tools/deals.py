"""Prints the deal log: recent deals with the hands, the bids and why.

  python -m schnaps_web.tools.deals [--last 10] [--contract Lomt]
      [--table NAME] [--bot 2a] [--cards] [--json] [--db-dir DIR]

Every finished deal is logged (db.py, table "deals"), whether or not its
set ended: the players, each seat's five cards as dealt, the trump, every
move in order and the result. A bot's bid also carries the value it gave
each bid it could make (expected points for its pair, bidding.estimate,
after the hard rules), so a dubious call shows what the bot expected; a
human's Fleck shows the chance the button offered.

  --contract   only deals played as this contract (Normal, Schnapser, Lomt,
               Bauern, Jodler, Hermort)
  --table      only deals of tables with this name
  --bot        only deals where this bot (name or label: 2a, Verona) sat
  --cards      also list the card play, trick by trick
  --json       the raw entries, one JSON object per line

Hands are written rank + suit: A Z K O U (As, Zehn, Koenig, Ober, Unter),
h c p k (Herz, Caro, Pik, Kreuz): "Ah" is the Herz As. A human's Fleck
decision in a Normal game shows the bots' estimate of their pair winning
it (the button shows it from 55%).

The database is the site's own: SCHNAPS_WEB_DB_DIR, else data/db (the
Docker image sets /data/db). It may run while the site is up.

On the server:  docker compose exec schnaps python -m schnaps_web.tools.deals --contract Lomt
"""

import argparse
import json
import sys

from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import db as db_lib
from schnaps_web import rating as rating_lib

#: The log's card codes (the client's: "Th") to the German letters printed.
RANKS = {"A": "A", "T": "Z", "K": "K", "Q": "O", "J": "U"}
SUITS = {"h": "h", "d": "c", "s": "p", "c": "k"}
RANK_ORDER = "AZKOU"
SUIT_ORDER = "hcpk"


def card(code: str) -> str:
  """ "Th" -> "Zh" (Herz Zehn)."""
  return RANKS[code[0]] + SUITS[code[1]]


def hand_text(codes) -> str:
  """A hand in German letters, by suit (Herz, Caro, Pik, Kreuz), best first."""
  cards = sorted((card(c) for c in codes),
                 key=lambda c: (SUIT_ORDER.index(c[1]), RANK_ORDER.index(c[0])))
  return " ".join(cards)


def _who(players, seat: int) -> str:
  p = players[seat]
  if p.get("kind") == "bot":
    return f"{p['name']} ({rating_lib.bot_label(p.get('bot') or '')})"
  return p.get("name") or "-"


def _pair(players, pair: int) -> str:
  return f"{players[pair]['name']} & {players[pair + 2]['name']}"


def format_deal(d: dict, cards: bool = False) -> str:
  """One logged deal as text."""
  players = d["players"]
  out = []
  head = f"{d['time']}  {d.get('table')!r}  set {d['set_number']}  deal {d['number']}"
  contract = d["contract"]
  if d.get("declarer") is not None:
    contract += f" by {_who(players, d['declarer'])}"
  if d.get("flecks"):
    contract += f", {d['flecks']} fleck" + ("s" if d["flecks"] > 1 else "")
  won = f"{_pair(players, d['winner'])} won {d['points']}"
  need = d.get("needBefore")
  out.append(head)
  out.append(f"  {contract}: {won}"
             + (f"  (needed {need[0]}/{need[1]} before)" if need else ""))
  if d.get("throw"):
    out.append(f"  ended by {d['throw'].get('text')}")
  if d.get("flagged"):
    out.append("  flagged by " + ", ".join(
        players[i]["name"] for i in d["flagged"]))
  out.append(f"  trump {d.get('trump')}, dealer {_who(players, d['dealer'])}")
  width = max(len(_who(players, i)) for i in range(4))
  for i, hand in enumerate(d.get("hands") or []):
    out.append(f"    {_who(players, i):<{width}}  {hand_text(hand)}")
  plays = []
  for m in d.get("moves") or []:
    who = _who(players, m["seat"])
    text = m["text"]
    if text.startswith("Play ") or text.startswith("Declare "):
      plays.append(f"{players[m['seat']]['name']}: {text.split(' ', 1)[1]}")
      continue
    line = f"    {who:<{width}}  {text}"
    values = (m.get("why") or {}).get("values")
    if values:
      line += "   [" + ", ".join(f"{k} {v:+.2f}" for k, v in values.items()) + "]"
    chances = {k: v for k, v in (m.get("chances") or {}).items() if v is not None}
    if chances:
      line += "   [success " + ", ".join(f"{k} {v:.0%}" for k, v in chances.items()) + "]"
    if m.get("fleckChance") is not None:
      line += f"   [chance to win the Normal game {m['fleckChance']:.0%}]"
    out.append(line)
  if cards and plays:
    for t in range(0, len(plays), 4):
      out.append(f"    trick {t // 4 + 1}: " + ", ".join(plays[t:t + 4]))
  return "\n".join(out)


def main(argv=None) -> int:
  p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  p.add_argument("--last", type=int, default=10, help="how many deals (newest)")
  p.add_argument("--contract", default=None)
  p.add_argument("--table", default=None)
  p.add_argument("--bot", default=None)
  p.add_argument("--cards", action="store_true")
  p.add_argument("--json", action="store_true")
  p.add_argument("--db-dir", default=None,
                 help="the database's directory (default: the site's)")
  args = p.parse_args(argv)
  directory = args.db_dir or config_lib.from_env().db_dir
  if not directory:
    print("No database directory (SCHNAPS_WEB_DB_DIR is empty).", file=sys.stderr)
    return 2
  bot = None
  if args.bot:
    try:
      (bot,) = bots_lib.parse_bot_list(args.bot)
    except ValueError as e:
      print(e, file=sys.stderr)
      return 2
  db = db_lib.Db(directory)
  try:
    # Read more when filtering by bot: the filter runs here.
    found = db.deals(args.last if bot is None else db_lib.MAX_LOGGED_DEALS,
                     args.contract, args.table)
  finally:
    db.close()
  if bot is not None:
    found = [d for d in found if any(p.get("bot") == bot for p in d["players"])]
    found = found[-args.last:]
  if not found:
    print("No logged deals match.", file=sys.stderr)
    return 1
  for d in found:
    print(json.dumps(d) if args.json else format_deal(d, args.cards) + "\n")
  return 0


if __name__ == "__main__":
  sys.exit(main())
