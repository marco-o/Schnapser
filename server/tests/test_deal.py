"""schnaps_web.deal: whole deals, privacy of frames, turn checks."""

import random

import pyspiel
import pytest

from schnaps_web import deal as deal_lib
from schnaps_web import match


@pytest.fixture(scope="module")
def game():
  return pyspiel.load_game(deal_lib.GAME_STRING)


def _random_deal(game, dealer, seed, check=None):
  rng = random.Random(seed)
  d = deal_lib.Deal(game, dealer, rng)
  while not d.is_over:
    if check:
      check(d)
    seat = d.to_move()
    legal = d.state.legal_actions()
    a = rng.choice(legal)
    if 32 in legal and rng.random() < 0.7:
      a = 32  # mostly pass, so some deals stay Normal
    d.apply(seat, a)
  return d


def test_whole_deals_and_results(game):
  contracts = set()
  for seed in range(40):
    dealer = seed % 4
    d = _random_deal(game, dealer, seed)
    res = d.result()
    assert res["returns"] == list(d.state.returns())
    pair, points = match.deal_winner(res["returns"], dealer)
    assert points > 0 and pair in (0, 1)
    contracts.add(res["contract"])
    if res["contract"] == "Normal":
      assert res["declarer"] is None
    else:
      assert 0 <= res["declarer"] < 4
  assert "Normal" in contracts and len(contracts) > 2


def test_the_caller_sits_left_of_the_dealer(game):
  for dealer in range(4):
    d = deal_lib.Deal(game, dealer, random.Random(dealer))
    # The first decision is the trump choice, by the Caller.
    assert d.to_move() == (dealer + 1) % 4
    assert d.frame(None)["seatMap"][0] == (dealer + 1) % 4


def _check_privacy(d):
  for seat in range(4):
    f = d.frame(seat)
    me = f["viewer"]["seat"]
    assert me == d.game_seat(seat)
    for entry in f["presentation"]["view"]["seats"]:
      if entry["seat"] != me:
        assert all(c is None for c in entry["cards"])
    if d.to_move() == seat:
      ids = sorted(a["id"] for a in f["presentation"]["actions"])
      assert ids == sorted(d.state.legal_actions())
    else:
      assert f["presentation"]["actions"] == []
  spectator = d.frame(None)
  assert spectator["viewer"]["seat"] is None
  assert spectator["presentation"]["actions"] == []
  for entry in spectator["presentation"]["view"]["seats"]:
    assert all(c is None for c in entry["cards"])


def test_frames_hide_other_hands(game):
  for seed in range(6):
    _random_deal(game, seed % 4, 100 + seed, check=_check_privacy)


def test_each_pair_sees_only_its_own_taken_tricks(game):
  some = 0

  def check(d):
    nonlocal some
    tricks = [
        t for t in d.log()["tricks"] if t["winner"] is not None
    ]
    assert d.frame(None)["presentation"]["view"]["taken"] == []
    assert d.frame(None, reveal=True)["presentation"]["view"]["taken"] == []
    for seat in range(4):
      taken = d.frame(seat)["presentation"]["view"]["taken"]
      # The log counts table seats, the frame game seats.
      got = [[c["card"] for c in t["cards"]] for t in taken]
      assert got == [
          [c["card"] for c in t["cards"]]
          for t in tricks
          if t["winner"] % 2 == seat % 2
      ]
      assert all(t["winner"] % 2 == d.game_seat(seat) % 2 for t in taken)
      some += len(taken)

  for seed in range(6):
    check(_random_deal(game, seed % 4, 200 + seed, check=check))
  assert some > 0


def test_moves_out_of_turn_or_illegal_are_refused(game):
  d = deal_lib.Deal(game, 0, random.Random(1))
  mover = d.to_move()
  other = (mover + 1) % 4
  legal = d.state.legal_actions()
  with pytest.raises(deal_lib.DealError):
    d.apply(other, legal[0])
  illegal = next(a for a in range(39) if a not in legal)
  with pytest.raises(deal_lib.DealError):
    d.apply(mover, illegal)
  with pytest.raises(deal_lib.DealError):
    d.result()
  finished = _random_deal(game, 0, 2)
  with pytest.raises(deal_lib.DealError):
    finished.apply(0, 0)
  assert finished.frame(0)["returns"] is not None


def test_declarations_are_in_every_view(game):
  # Find deals where a 20 or 40 is declared (actions 20..27).
  seen = 0
  for seed in range(400):
    d = _random_deal(game, seed % 4, 1000 + seed)
    hist = [
        (i.player, i.action) for i in d.state.full_history() if i.player >= 0
    ]
    decl = [(p, a) for p, a in hist if 20 <= a < 28]
    if not decl:
      continue
    seen += 1
    for viewer in (None, 0, 2):
      view = d.frame(viewer)["presentation"]["view"]
      got = view["declarations"]
      assert [g["seat"] for g in got] == [p for p, _ in decl]
      for g, (_, a) in zip(got, decl):
        assert g["points"] in (20, 40)
        assert g["suit"] == "hdsc"[(a - 20) // 2]
        assert 0 <= g["trick"] < 5
    if seen >= 5:
      break
  assert seen >= 1


def test_bids_and_call_labels(game):
  from schnaps_web.game import success
  chances = 0
  for seed in range(30):
    d = deal_lib.Deal(game, 0, random.Random(seed))
    rng = random.Random(seed)
    d.apply(d.to_move(), rng.choice(d.state.legal_actions()))  # the trump
    while not d.is_over and 32 in d.state.legal_actions():
      seat = d.to_move()
      f = d.frame(seat)
      for a in f["presentation"]["actions"]:
        if 34 <= a["id"] <= 38:
          assert not a["label"].startswith("Call")
          assert a["hint"]["button"] == a["label"]
          if "chance" in a["hint"]:
            chances += 1
            assert 0.0 <= a["hint"]["chance"] <= 1.0
      d.apply(seat, rng.choice(d.state.legal_actions()))
    bids = d.frame(None)["presentation"]["view"]["bids"]
    assert bids and all(b["bid"] in ("Pass", "Fleck", "Schnapser", "Lomt", "Bauern", "Jodler", "Hermort") for b in bids)
    assert bids[0]["seat"] == 0
  assert chances > 0
  # The table: a hand of all five trumps is a near-sure Schnapser for the
  # Caller; class keys put the trump first, the rest descending.
  trump = 0
  cards = [0, 1, 2, 3, 4]
  assert success.class_key(cards, trump, True) == "31,0,0,0"
  assert success.class_key([5, 6, 15, 16, 17], 0, True) == "0,7,3,0"
  assert success.class_key([5, 6, 15, 16, 17], 0, False) == "7,3,0,0"
  assert success.chance("Schnapser", cards, trump, 0) > 0.9
  assert success.chance("Jodler", cards, trump, 0) is None


def test_reveal_shows_every_hand(game):
  d = deal_lib.Deal(game, 1, random.Random(3))
  d.apply(d.to_move(), d.state.legal_actions()[0])  # the trump; all dealt
  assert all(c is None for c in d.frame(None)["presentation"]["view"]["seats"][1]["cards"])
  f = d.frame(None, reveal=True)
  for entry in f["presentation"]["view"]["seats"]:
    assert entry["cards"] and None not in entry["cards"]
  assert f["presentation"]["actions"] == []


def test_a_deal_that_ends_early_shows_every_hand_left(game):
  early = 0
  for seed in range(60):
    d = _random_deal(game, seed % 4, seed)
    left = d.frame(None, reveal=True)["presentation"]["view"]["seats"]
    if not any(s["cards"] for s in left):
      continue  # played to the last trick: nothing left to show
    early += 1
    for viewer in (None, 0, 1, 2, 3):
      seats = d.frame(viewer)["presentation"]["view"]["seats"]
      assert seats == left, (seed, viewer)
  assert early > 0, "no random deal ended early"
