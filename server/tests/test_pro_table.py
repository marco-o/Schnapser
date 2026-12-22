""" "Open table +": the deal's points and tricks are sent to nobody
until the deal is over."""

import random

from fastapi import testclient
import pyspiel
import pytest

from schnaps_web import app as app_lib
from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import deal as deal_lib
from schnaps_web import table as table_lib

SLOW = config_lib.Settings(bot_delay=60.0, deal_pause=60.0, client_dir="/nonexistent")


@pytest.fixture
def client():
  bots = {"random": bots_lib.RandomBot(seed=1)}
  with testclient.TestClient(app_lib.create_app(SLOW, bots)) as c:
    yield c


@pytest.fixture(scope="module")
def game():
  return pyspiel.load_game(deal_lib.GAME_STRING)


def _create(client, **extra):
  return client.post(
      "/api/tables", json={"name": "T", "player": "Anna", "seat": 0, **extra}
  )


def _started(client, **extra):
  """Every kind of viewer's snapshot of a started table."""
  made = _create(client, **extra).json()
  tid, token = made["id"], made["token"]
  head = {"X-Seat-Token": token}
  for seat in (1, 2, 3):
    r = client.put(f"/api/tables/{tid}/seats/{seat}/bot", json={"bot": "random"}, headers=head)
    assert r.status_code == 200, r.text
  assert client.post(f"/api/tables/{tid}/start", headers=head).status_code == 200
  table = client.app.state.lobby.tables[tid]
  return [table.snapshot(token), table.snapshot(None), table.snapshot(None, reveal=True)]


def test_a_pro_table_sends_no_score_or_tricks(client):
  for snap in _started(client, pro=True):
    view = snap["frame"]["presentation"]["view"]
    assert snap["pro"] is True
    assert view["score"] is None and view["tricks"] is None
    # The set's score is still there.
    assert snap["match"]["need"] == [31, 31]
  assert client.get("/api/tables").json()[0]["pro"] is True


@pytest.mark.parametrize("resign", [False, True])
def test_the_score_shows_once_the_deal_is_over(game, resign):
  t = table_lib.Table("t", "T", {}, SLOW, game, random.Random(3), pro=True)
  t.deal = deal_lib.Deal(game, 0, random.Random(3))
  rng = random.Random(3)
  while not t.deal.is_over:
    for viewer in (0, 1, None):
      view = t._frame(viewer, False)["presentation"]["view"]
      assert view["score"] is None and view["tricks"] is None
    seat = t.deal.to_move()
    if resign and t.deal.can_resign(seat):
      t.deal.resign(seat)
      continue
    legal = t.deal.state.legal_actions()
    t.deal.apply(seat, 32 if 32 in legal else rng.choice(legal))
  for viewer in (0, 1, None):
    frame = t._frame(viewer, False)["presentation"]["view"]
    assert frame == t.deal.frame(viewer)["presentation"]["view"]
    assert len(frame["score"]) == 2 and len(frame["tricks"]) == 2


def test_a_plain_table_sends_them(client):
  for snap in _started(client):
    view = snap["frame"]["presentation"]["view"]
    assert snap["pro"] is False
    assert view["score"] == [0, 0] and view["tricks"] == [0, 0]


def test_pro_must_be_a_boolean(client):
  assert _create(client, pro="yes").status_code == 400
  assert client.get("/api/tables").json() == []
