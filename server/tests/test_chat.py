"""The table chat: seated humans talk, spectators only read (table.Table.chat)."""

from fastapi import testclient
import pytest

from schnaps_web import app as app_lib
from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import table as table_lib

FAST = config_lib.Settings(bot_delay=0.0, deal_pause=0.0, client_dir="/nonexistent")


@pytest.fixture
def client():
  bots = {"random": bots_lib.RandomBot(seed=1)}
  with testclient.TestClient(app_lib.create_app(FAST, bots)) as c:
    yield c


def _create(client, seat=0, name="Anna"):
  r = client.post("/api/tables", json={"name": "Stammtisch", "player": name, "seat": seat})
  assert r.status_code == 200, r.text
  return r.json()["id"], r.json()["token"]


def _next(ws, kind):
  """The next message of type `kind`, skipping snapshots."""
  for _ in range(50):
    m = ws.receive_json()
    if m["type"] == kind:
      return m
  raise AssertionError(f"no {kind}")


def test_seated_players_talk_and_spectators_read(client):
  tid, anna = _create(client)
  ben = client.post(f"/api/tables/{tid}/seats/2", json={"player": "Ben"}).json()["token"]
  with client.websocket_connect(f"/ws/tables/{tid}?token={anna}") as a, \
       client.websocket_connect(f"/ws/tables/{tid}?token={ben}") as b, \
       client.websocket_connect(f"/ws/tables/{tid}") as spectator:
    a.send_json({"type": "chat", "text": "  Servus! 🃏\nwho deals? "})
    for ws in (a, b, spectator):
      m = _next(ws, "chat")["message"]
      assert m["name"] == "Anna" and m["seat"] == 0
      assert m["text"] == "Servus! 🃏 who deals?"
    # Markup stays text: the client shows it as such.
    b.send_json({"type": "chat", "text": "<b>hi</b>"})
    assert _next(spectator, "chat")["message"]["text"] == "<b>hi</b>"
    # A spectator cannot send; only they hear why.
    spectator.send_json({"type": "chat", "text": "hello"})
    assert _next(spectator, "chatError")["error"] == table_lib.CHAT_ONLY_SEATED
    # Empty and too long lines are refused.
    a.send_json({"type": "chat", "text": "   "})
    assert _next(a, "chatError")["error"] == table_lib.CHAT_EMPTY
    a.send_json({"type": "chat", "text": "x" * (table_lib.CHAT_MAX + 1)})
    assert _next(a, "chatError")["error"] == table_lib.CHAT_TOO_LONG
    a.send_text("ping")  # still just a keep-alive
  # A new connection gets the lines so far.
  with client.websocket_connect(f"/ws/tables/{tid}") as late:
    log = _next(late, "chatLog")["messages"]
  assert [m["text"] for m in log] == ["Servus! 🃏 who deals?", "<b>hi</b>"]
  assert [m["id"] for m in log] == [1, 2]


def test_rate_limit_and_history_cap():
  t = table_lib.Table("t1", "T", {}, FAST, game=None)
  anna = t.sit(0, "Anna", creator=True)
  for i in range(table_lib.CHAT_BURST):
    t.chat(anna, f"line {i}", now=100.0 + i * 0.1)
  with pytest.raises(table_lib.TableError, match="too many messages"):
    t.chat(anna, "one more", now=101.0)
  # Once the window has passed, the seat may talk again.
  t.chat(anna, "later", now=100.0 + table_lib.CHAT_WINDOW + 1)
  for i in range(table_lib.CHAT_HISTORY):
    t.chat(anna, f"n{i}", now=1000.0 + i * table_lib.CHAT_WINDOW)
  log = t.chat_log()
  assert len(log) == table_lib.CHAT_HISTORY
  assert log[0]["text"] == "n0" and log[-1]["text"] == f"n{table_lib.CHAT_HISTORY - 1}"
  # Nobody seated with the token: refused.
  with pytest.raises(table_lib.Forbidden):
    t.chat(None, "hi")
  with pytest.raises(table_lib.Forbidden):
    t.chat("not-a-token", "hi")
