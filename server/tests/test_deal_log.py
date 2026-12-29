"""The deal log: every finished deal with its hands, moves and why
(deal.Deal.log, table._log_deal, db.Db.record_deal, tools/deals.py)."""

import random
import time

from fastapi import testclient
import pyspiel

from schnaps_web import app as app_lib
from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import db as db_lib
from schnaps_web import deal as deal_lib
from schnaps_web.tools import deals as deals_tool

FAST = config_lib.Settings(bot_delay=0.0, deal_pause=0.0, client_dir="/nonexistent")


class _Explaining(bots_lib.RandomBot):
  """A random bot that explains its bids as a NeuralBot does."""

  def choose_explained(self, state, seat, set_need=None):
    action = self.choose(state, seat, set_need)
    bids = [a for a in state.legal_actions() if a >= 32]
    return action, ({"values": {a: float(a - 32) for a in bids}} if bids else None)


def test_a_deal_records_its_hands_and_moves():
  game = pyspiel.load_game(deal_lib.GAME_STRING)
  rng = random.Random(4)
  d = deal_lib.Deal(game, dealer=1, rng=random.Random(9))
  while not d.is_over:
    seat = d.to_move()
    d.apply(seat, rng.choice(d.state.legal_actions()), by=f"p{seat}",
            why={"values": {32: 0.5}} if 32 in d.state.legal_actions() else None)
  log = d.log()
  assert log["trump"] in ("Herz", "Caro", "Pik", "Kreuz")
  cards = [c for h in log["hands"] for c in h]
  assert all(len(h) == 5 for h in log["hands"]) and len(set(cards)) == 20
  first = log["moves"][0]
  assert first["text"].startswith("Trump: ") and first["by"] == f"p{first['seat']}"
  assert first["seat"] == (1 + 1) % 4  # the Caller: the dealer's left
  why = [m["why"] for m in log["moves"] if "why" in m]
  assert why and all(w == {"values": {"Pass": 0.5}} for w in why)
  assert len(log["moves"]) == len(
      [h for h in d.state.full_history() if h.player >= 0])


def test_the_log_keeps_the_newest_and_filters(monkeypatch):
  monkeypatch.setattr(db_lib, "MAX_LOGGED_DEALS", 3)
  db = db_lib.Db()
  for i, contract in enumerate(["Normal", "Lomt", "Normal", "Lomt", "Bauern"]):
    db.record_deal({"table": "T" if i % 2 else "U", "contract": contract, "number": i})
  assert [d["number"] for d in db.deals()] == [2, 3, 4]
  assert [d["number"] for d in db.deals(contract="lomt")] == [3]
  assert [d["number"] for d in db.deals(table="u")] == [2, 4]
  assert [d["number"] for d in db.deals(limit=1)] == [4]
  assert "time" in db.deals()[0]


def test_played_deals_are_logged_with_the_bots_reasons(tmp_path):
  settings = config_lib.Settings(bot_delay=0.0, deal_pause=0.0,
                                 client_dir="/nonexistent", db_dir=str(tmp_path))
  bots = {"basic": _Explaining(seed=2)}
  with testclient.TestClient(app_lib.create_app(settings, bots)) as c:
    r = c.post("/api/tables", json={"name": "Logged", "player": "Gast", "seat": 0})
    tid, tok = r.json()["id"], r.json()["token"]
    h = {"X-Seat-Token": tok}
    for seat in (1, 2, 3):
      c.put(f"/api/tables/{tid}/seats/{seat}/bot", json={"bot": "basic"}, headers=h)
    c.post(f"/api/tables/{tid}/start", headers=h)
    deadline = time.time() + 60
    rng = random.Random(1)
    while time.time() < deadline:
      t = c.get("/api/tables").json()[0]
      if t["need"] and sum(31 - n for n in t["need"]) > 0:
        break  # a deal has been scored
      with c.websocket_connect(f"/ws/tables/{tid}?token={tok}") as ws:
        snap = ws.receive_json()
      acts = (snap["frame"] or {}).get("presentation", {}).get("actions") or []
      if acts:
        c.post(f"/api/tables/{tid}/actions",
               json={"action": rng.choice(acts)["id"]}, headers=h)
      else:
        time.sleep(0.01)
  db = db_lib.Db(str(tmp_path))
  (d, *_) = db.deals()
  assert d["table"] == "Logged" and d["players"][0] == {
      "name": "Gast", "kind": "human", "bot": None}
  assert d["needBefore"] == [31, 31] and d["contract"]
  assert {m["by"] for m in d["moves"]} <= {"Gast", "bot basic"}
  bot_bids = [m for m in d["moves"] if m["by"] == "bot basic" and m["action"] >= 32]
  assert all("values" in m["why"] for m in bot_bids)
  text = deals_tool.format_deal(d, cards=True)
  assert "'Logged'" in text and "Gast" in text and "trick 1:" in text


def test_the_tool_prints_and_filters(tmp_path, capsys):
  db = db_lib.Db(str(tmp_path))
  players = [{"name": n, "kind": "bot", "bot": b}
             for n, b in (("A", "2a"), ("B", "basic"), ("C", "2a"), ("D", "basic"))]
  base = {"table": "T", "set_number": 1, "dealer": 0, "declarer": 1, "flecks": 0,
          "winner": 0, "points": 9, "needBefore": [31, 31], "trump": "Herz",
          "hands": [["Ah", "Th", "Kh", "Qh", "Jh"], ["As"] + ["Kd"] * 4,
                    [], [], ], "players": players}
  db.record_deal({**base, "number": 1, "contract": "Lomt", "moves": [
      {"seat": 1, "action": 35, "text": "Lomt", "by": "bot basic",
       "why": {"values": {"Pass": 1.0, "Lomt": 2.5}}}]})
  db.record_deal({**base, "number": 2, "contract": "Normal", "declarer": None,
                  "moves": []})
  db.close()
  assert deals_tool.main(["--db-dir", str(tmp_path), "--contract", "Lomt"]) == 0
  out = capsys.readouterr().out
  assert "Lomt by B (Bologna): A & C won 9" in out
  assert "Ah Zh Kh Oh Uh" in out and "[Pass +1.00, Lomt +2.50]" in out
  assert "deal 2" not in out
  assert deals_tool.main(["--db-dir", str(tmp_path), "--bot", "Verona"]) == 0
  assert deals_tool.main(["--db-dir", str(tmp_path), "--contract", "Hermort"]) == 1
  assert deals_tool.main(["--db-dir", str(tmp_path), "--bot", "Roma"]) == 2


def test_a_deal_records_its_tricks_and_bid_chances():
  game = pyspiel.load_game(deal_lib.GAME_STRING)
  rng = random.Random(7)
  d = deal_lib.Deal(game, dealer=2, rng=random.Random(3))
  while not d.is_over:
    d.apply(d.to_move(), rng.choice(d.state.legal_actions()), by="x")
  log = d.log()
  callers = [m for m in log["moves"] if "chances" in m]
  assert callers, "some move had calls to choose from"
  assert all(set(m["chances"]) <= {"Schnapser", "Lomt", "Bauern", "Jodler", "Hermort"}
             for m in callers)
  assert all(v is None or 0 <= v <= 1 for m in callers for v in m["chances"].values())
  plays = [m for m in log["moves"] if m["text"].startswith(("Play ", "Declare "))]
  cards = [c for t in log["tricks"] for c in t["cards"]]
  assert len(cards) == len(plays)
  assert [c["seat"] for c in cards] == [m["seat"] for m in plays]
  for t in log["tricks"]:
    if len(t["cards"]) == 4:
      assert t["winner"] in {c["seat"] for c in t["cards"]}
  # Each trick but the first is led by the last one's winner.
  for prev, nxt in zip(log["tricks"], log["tricks"][1:]):
    assert nxt["cards"][0]["seat"] == prev["winner"]
  assert log["flagged"] == [] and log["shown"] == []
  d.flag(3)
  assert d.log()["flagged"] == [3]


def test_flagged_deals_are_found_listed_and_dropped_like_others(monkeypatch):
  monkeypatch.setattr(db_lib, "MAX_LOGGED_DEALS", 3)
  db = db_lib.Db()
  players = [{"name": n, "kind": "human", "bot": None} for n in "ABCD"]
  for i in range(1, 6):
    db.record_deal({"match": "m1", "number": i, "table": "T", "players": players,
                    "flagged": [0] if i in (1, 4) else []})
  # The oldest go, flagged or not.
  assert [d["number"] for d in db.deals(limit=10)] == [3, 4, 5]
  assert db.deal("m1", 4)["number"] == 4 and db.deal("m1", 1) is None
  assert db.deal("m2", 4) is None
  assert [d["number"] for d in db.deal_list(flagged=True)] == [4]
  assert db.flag_deal("m1", 5, [1, 2])
  assert not db.flag_deal("m1", 9, [1])
  assert [d["number"] for d in db.deal_list(flagged=True)] == [5, 4]
  assert db.deal("m1", 5)["flagged"] == [1, 2]
  assert db.flag_deal("m1", 5, [])
  assert [d["number"] for d in db.deal_list(flagged=True)] == [4]
  assert [d["number"] for d in db.deal_list(limit=2)] == [5, 4]
  assert [d["number"] for d in db.deal_list(limit=2, offset=2)] == [3]
  assert len(db.deal_list(player="b")) == 3 and db.deal_list(player="Z") == []


def test_the_admin_flags_a_deal_and_reads_it(tmp_path):
  db_lib.Db(str(tmp_path)).set_admin_password("admin-pass-1")
  settings = config_lib.Settings(bot_delay=0.0, deal_pause=30.0,
                                 client_dir="/nonexistent", db_dir=str(tmp_path))
  bots = {"basic": bots_lib.RandomBot(seed=5)}
  with testclient.TestClient(app_lib.create_app(settings, bots)) as c:
    akey = {"X-User-Key": c.post("/api/login", json={
        "username": "admin", "password": "admin-pass-1"}).json()["key"]}
    r = c.post("/api/tables", json={"name": "Flag", "seat": 0}, headers=akey)
    tid, tok = r.json()["id"], r.json()["token"]
    h = {"X-Seat-Token": tok}
    g = c.post(f"/api/tables/{tid}/seats/2", json={"player": "Gast"}).json()["token"]
    c.put(f"/api/tables/{tid}/seats/1/bot", json={"bot": "basic"}, headers=h)
    c.put(f"/api/tables/{tid}/seats/3/bot", json={"bot": "basic"}, headers=h)
    c.post(f"/api/tables/{tid}/start", headers=h)
    assert c.post(f"/api/tables/{tid}/flag", json={"on": True}).status_code == 403
    # Any seated player flags (the guest here); only the admin reads.
    assert c.post(f"/api/tables/{tid}/flag", json={"on": True},
                  headers={"X-Seat-Token": g}).json()["ok"]
    assert c.post(f"/api/tables/{tid}/flag", json={"on": True}, headers=h).json()["ok"]
    rng = random.Random(2)
    deadline = time.time() + 60
    snap = None
    while time.time() < deadline:
      for t in (tok, g):
        with c.websocket_connect(f"/ws/tables/{tid}?token={t}") as ws:
          snap = ws.receive_json()
        if snap["phase"] != "playing":
          break
        acts = (snap["frame"] or {}).get("presentation", {}).get("actions") or []
        if acts:
          c.post(f"/api/tables/{tid}/actions", json={"action": rng.choice(acts)["id"]},
                 headers={"X-Seat-Token": t})
      if snap["phase"] != "playing":
        break
      time.sleep(0.01)
    with c.websocket_connect(f"/ws/tables/{tid}?token={tok}") as ws:
      snap = ws.receive_json()
    assert snap["phase"] in ("deal_over", "match_over") and snap["flagged"]
    ref = snap["dealRef"]
    assert ref == {"match": snap["matchId"], "number": 1}
    # Only the admin reads the log.
    assert c.get("/api/deals").status_code == 401
    gkey = {"X-User-Key": c.post("/api/accounts", json={
        "username": "anna", "password": "anna-pass-1"}).json()["key"]}
    assert c.get("/api/deals", headers=gkey).status_code == 403
    assert c.get(f"/api/deals/{ref['match']}/1", headers=gkey).status_code == 403
    listed = c.get("/api/deals?flagged=1", headers=akey).json()
    assert listed["more"] is False
    assert [(d["match"], d["number"], d["flagged"]) for d in listed["deals"]] == [
        (ref["match"], 1, [0, 2])]
    d = c.get(f"/api/deals/{ref['match']}/1", headers=akey).json()
    assert d["table"] == "Flag" and len(d["hands"]) == 4 and "tricks" in d
    # Unflagged after the deal: the logged deal changes too.
    c.post(f"/api/tables/{tid}/flag", json={"on": False}, headers=h)
    c.post(f"/api/tables/{tid}/flag", json={"on": False}, headers={"X-Seat-Token": g})
    assert c.get("/api/deals?flagged=1", headers=akey).json()["deals"] == []
    assert c.get(f"/api/deals/{ref['match']}/1", headers=akey).json()["flagged"] == []
    sets = c.get("/api/deal-sets", headers=akey).json()
    assert sets["more"] is False and [(x["match"], x["set_number"]) for x in sets["sets"]] == [
        (ref["match"], 1)]
    assert [x["number"] for x in c.get(
        f"/api/deal-sets/{ref['match']}/1", headers=akey).json()] == [1]
    assert c.get("/api/deal-sets", headers=gkey).status_code == 403
    assert c.get(f"/api/deal-sets/{ref['match']}/1", headers=gkey).status_code == 403
    page = c.get("/api/deals?limit=1", headers=akey).json()
    assert len(page["deals"]) == 1 and page["more"] is False
    assert c.get(f"/api/deals/{ref['match']}/7", headers=akey).status_code == 404


def test_the_log_groups_deals_by_set():
  db = db_lib.Db()
  players = [{"name": n, "kind": "human", "bot": None} for n in "ABCD"]
  # Match m1: set 1 (deals 1-3, won by pair 1), set 2 (deal 4, unfinished);
  # then match m2, set 1 (deal 1, flagged).
  for match, number, set_number, need, flagged in [
      ("m1", 1, 1, [31, 22], []), ("m1", 2, 1, [19, 22], [2]),
      ("m1", 3, 1, [19, -3], []), ("m1", 4, 2, [28, 31], []),
      ("m2", 1, 1, [31, 25], [0, 1])]:
    db.record_deal({"match": match, "number": number, "set_number": set_number,
                    "table": "T" + match, "players": players, "need_after": need,
                    "flagged": flagged, "contract": "Normal", "points": 3})
  sets = db.set_list()
  assert [(s["match"], s["set_number"], s["deals"], s["flagged"], s["winner"])
          for s in sets] == [("m2", 1, 1, 1, None), ("m1", 2, 1, 0, None),
                             ("m1", 1, 3, 1, 1)]
  assert sets[2]["need"] == [19, -3] and sets[2]["table"] == "Tm1"
  assert sets[2]["players"] == list("ABCD")
  assert [s["match"] for s in db.set_list(flagged=True)] == ["m2", "m1"]
  assert [(s["match"], s["set_number"]) for s in db.set_list(limit=1, offset=1)] == [
      ("m1", 2)]
  assert [d["number"] for d in db.set_deals("m1", 1)] == [1, 2, 3]
  assert db.set_deals("m1", 1)[1]["flagged"] == [2]
  assert db.set_deals("m1", 1)[2]["need_after"] == [19, -3]
  assert db.set_deals("m3", 1) == []
