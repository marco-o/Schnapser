"""schnaps_web.bots.NeuralBot: the real models play legal moves, with a set."""

import os
import random

import pyspiel
import pytest

from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib

SETTINGS = config_lib.Settings()
MODELS = {
    "basic": (SETTINGS.basic_model_dir, "scripts/build_model.sh"),
    "large": (SETTINGS.large_model_dir, "scripts/build_large.sh"),
    "2a": (SETTINGS.mixed_model_dir, "scripts/build_mixed.sh"),
}


@pytest.fixture(scope="module", params=sorted(MODELS))
def bot(request):
  model, script = MODELS[request.param]
  if not os.path.isdir(os.path.join(model, "0")):
    pytest.skip(f"{model} is not built ({script})")
  return bots_lib.NeuralBot(
      model, warmup=False, name=request.param, label=request.param.title()
  )


@pytest.mark.parametrize("set_need", [None, (31, 31), (4, 25), (25, 4)])
def test_plays_whole_deals(bot, set_need):
  game = pyspiel.load_game("schnaps(max_flecks=2)")
  rng = random.Random(7)
  state = game.new_initial_state()
  while not state.is_terminal():
    if state.is_chance_node():
      acts, probs = zip(*state.chance_outcomes())
      state.apply_action(rng.choices(acts, probs)[0])
      continue
    action = bot.choose(state, state.current_player(), set_need)
    assert action in state.legal_actions()
    state.apply_action(action)
  assert max(state.returns()) > 0


def test_the_model_bids_with_the_set_aware_rule(bot):
  assert bot.rule is not None and bot.rule.name == "set_aware"


def test_the_catalog_offers_every_player_when_built():
  if not all(os.path.isdir(os.path.join(m, "0")) for m, _ in MODELS.values()):
    pytest.skip("every player must be built")
  catalog = bots_lib.make_bots(
      SETTINGS.basic_model_dir,
      SETTINGS.large_model_dir,
      SETTINGS.mixed_model_dir,
  )
  assert [(b.name, b.label) for b in catalog.values()] == [
      ("basic", "Bologna"),
      ("large", "Firenze"),
      ("2a", "Verona"),
      ("napoli", "Napoli"),
  ]


# -- the bots offered (settings.bots, SCHNAPS_WEB_BOTS) -----------------------


def test_the_bot_list_takes_names_and_labels():
  assert bots_lib.parse_bot_list("") is None
  assert bots_lib.parse_bot_list(" , ") is None
  assert bots_lib.parse_bot_list("basic,2a") == {"basic", "2a"}
  assert bots_lib.parse_bot_list("Bologna, verona ,NAPOLI") == {"basic", "2a", "napoli"}
  with pytest.raises(ValueError, match="unknown bot 'Roma'"):
    bots_lib.parse_bot_list("basic,Roma")


class _FakeNeural:
  loaded = []

  def __init__(self, model_dir, name, label):
    self.name, self.label = name, label
    _FakeNeural.loaded.append(name)


@pytest.fixture
def fake_models(monkeypatch):
  """make_bots without loading networks: every model counts as built."""
  # pylint: disable-next=g-import-not-at-top
  from open_spiel.python.scale.ckpt import artifact
  _FakeNeural.loaded = []
  monkeypatch.setattr(bots_lib, "NeuralBot", _FakeNeural)
  monkeypatch.setattr(artifact, "exists", lambda d, step: d != "missing")


def _catalog(only, large="large_dir"):
  return bots_lib.make_bots("basic_dir", large, "mixed_dir", only=only)


def test_only_the_listed_bots_are_offered_and_loaded(fake_models):
  assert list(_catalog("")) == ["basic", "large", "2a", "napoli"]
  _FakeNeural.loaded = []
  catalog = _catalog("basic,2a")
  assert list(catalog) == ["basic", "2a"] and _FakeNeural.loaded == ["basic", "2a"]
  # Napoli bids as Bologna: Bologna loads for it without being offered.
  _FakeNeural.loaded = []
  catalog = _catalog("Verona,Napoli")
  assert list(catalog) == ["2a", "napoli"] and _FakeNeural.loaded == ["basic", "2a"]
  assert catalog["napoli"]._bidder.name == "basic"  # pylint: disable=protected-access


def test_a_listed_bot_that_is_not_built_stops_the_start(fake_models):
  assert list(_catalog("", large="missing")) == ["basic", "2a", "napoli"]
  with pytest.raises(ValueError, match="large"):
    _catalog("basic,Firenze", large="missing")
  with pytest.raises(ValueError, match="napoli"):
    bots_lib.make_bots("basic_dir", only="napoli", search_samples=0)


def test_the_normal_chance_of_a_first_fleck_only(bot):
  game = pyspiel.load_game("schnaps(max_flecks=2)")
  rng = random.Random(11)
  state = game.new_initial_state()
  while state.is_chance_node() or 33 not in state.legal_actions():
    if state.is_chance_node():
      acts, probs = zip(*state.chance_outcomes())
      state.apply_action(rng.choices(acts, probs)[0])
    else:
      state.apply_action(state.legal_actions()[0])
  seat = state.current_player()
  chance = bot.normal_chance(state, seat)
  assert 0.0 <= chance <= 1.0
  state.apply_action(33)  # a fleck; the next seat is the other pair's
  assert 33 in state.legal_actions() and state.current_player() % 2 != seat % 2
  assert bot.normal_chance(state, state.current_player()) is None


def test_the_fleck_advisor_prefers_bologna():
  class Judge:
    def __init__(self, name):
      self.name = name

    def normal_chance(self, *args):
      return None

  assert bots_lib.fleck_advisor({"random": bots_lib.RandomBot()}) is None
  assert bots_lib.fleck_advisor({"2a": Judge("2a")}).name == "2a"
  some = {"2a": Judge("2a"), "large": Judge("large")}
  assert bots_lib.fleck_advisor(some).name == "large"
  assert bots_lib.fleck_advisor({**some, "basic": Judge("basic")}).name == "basic"
