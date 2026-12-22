"""A table: four seats, its players and bots, a match, the current deal.

Life cycle (`phase`):

  open        waiting for players; the creator seats people or bots
  playing     a deal is in progress
  deal_over   the deal's result shows for settings.deal_pause seconds, or
              longer while a seated player holds "Wait" (`wait`): the next
              deal starts once the pause is over and nobody online waits
  match_over  a pair won two sets; the creator may start a new match

Seats are "empty", "human" (a nickname and a private seat token) or "bot".
Anyone may take an empty seat at any time (also in a running match); the
creator may put a bot into any seat but a human's, take a bot out (its seat
becomes empty) and start the match once all four seats are filled. If the
seat to move is empty or its player is offline, play simply waits.

During the card play a seated player may also show their hand to the
opponents (`show`), and resign (`throw`), which ends the deal
(docs/cardthrowup.md). Bots never show and never resign.

Privacy: a connection's view is chosen by its token (the seat it holds);
without one it is a spectator's. Nobody is ever sent another seat's hand while the deal is on; once it is
over the cards left show to everyone (game.view.present).

Accounts and ratings (db.py, rating.py): a human sits either as a logged-in
user (Seat.user) or as a guest with a nickname; a guest may not take a
registered username. A user holds at most one seat per table. When a set
ends it is logged with all its deals; it is rated (both pairs' Elo
changes) only if every seat had the same identity (a user or a bot kind,
no guest, no empty seat) for the whole set and the two pairs differ.

Table chat (`chat`): a seated human may send a short line of text (emoji
included) to everyone watching the table; spectators read it but cannot
send. Each line goes to every connection as {"type": "chat", "message":
{...}}, and a new connection first gets the last CHAT_HISTORY lines as
{"type": "chatLog", "messages": [...]}. Lines are at most CHAT_MAX
characters, and a seat may send at most CHAT_BURST lines in any
CHAT_WINDOW seconds. Bots ignore the chat.

A seated human may also send a short voice clip (`chat_audio`): the bytes
the browser recorded (Opus in WebM or Ogg, or AAC in MP4), at most
CHAT_AUDIO_MAX_BYTES and CHAT_AUDIO_SECONDS long, kept as they are and
served back unchanged (`clip`). Its chat line carries "audio": {clip,
mime, seconds} instead of text; it counts against the same rate limit.
Only the last CHAT_AUDIO_KEEP clips are kept: older audio lines stay in
the chat but can no longer be played.

Every change is pushed to every connection as a snapshot (`snapshot`). Bot
moves are played by one driver task per table, with settings.bot_delay
before each, the network running in a worker thread.
"""

import asyncio
import collections
import dataclasses
import random
import secrets
import time
from typing import Any, Awaitable, Callable, Optional

import pyspiel

from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import deal as deal_lib
from schnaps_web import match as match_lib
from schnaps_web import rating as rating_lib
from schnaps_web.game import view as view_lib

NAME_MAX = 20

NAME_HAS_ACCOUNT = "that name belongs to an account; log in to use it"

# Why a finished set was not rated (Table._rate_set; the log's "unrated").
UNRATED_GUEST = "guest"  # a guest or an empty seat
UNRATED_SEATS = "seats changed"  # someone else sat in during the set
UNRATED_SAME_PAIR = "same pair"  # e.g. Basic+Basic against Basic+Basic

# The languages a table can show (the client translates; i18n/strings.ts).
LANGS = ("it", "de", "en")
DEFAULT_LANG = "it"

#: First names a seated bot gets, one not yet used at its table.
BOT_NAMES = (
    "Harry", "Hermione", "Ron", "Ginny", "Neville", "Luna", "Fred", "George",
    "Percy", "Bill", "Charlie", "Molly", "Arthur", "Albus", "Minerva",
    "Severus", "Rubeus", "Sirius", "Remus", "Nymphadora", "Draco", "Lucius",
    "Narcissa", "Bellatrix", "Cedric", "Cho", "Dean", "Seamus", "Lavender",
    "Parvati", "Padma", "Oliver", "Viktor", "Fleur", "Dobby", "Kreacher",
    "Horace", "Filius", "Pomona", "Sybill", "Gilderoy", "Dolores", "Argus",
    "Poppy", "Kingsley", "Alastor", "Aberforth", "Dudley", "Petunia",
    "Vernon", "Myrtle", "Winky", "Griphook", "Xenophilius", "Tom",
)


#: The longest chat line, in characters (Table.chat).
CHAT_MAX = 200
#: The chat lines a new connection gets (Table.chat_log).
CHAT_HISTORY = 50
#: A seat may send at most CHAT_BURST chat lines in any CHAT_WINDOW seconds.
CHAT_BURST = 5
CHAT_WINDOW = 10.0

#: Voice clips: the longest, in seconds; the largest, in bytes (30 s of
#: Opus at the client's 32 kbit/s is about 120 KB); how many a table keeps.
CHAT_AUDIO_SECONDS = 30
CHAT_AUDIO_MAX_BYTES = 400_000
CHAT_AUDIO_KEEP = 20
#: The recordings browsers make (MediaRecorder), by base MIME type.
CHAT_AUDIO_TYPES = ("audio/webm", "audio/ogg", "audio/mp4")

# The chat's error messages (the client translates them: errChat*).
CHAT_ONLY_SEATED = "only seated players may chat"
CHAT_EMPTY = "the message is empty"
CHAT_TOO_LONG = f"the message is longer than {CHAT_MAX} characters"
CHAT_TOO_FAST = "too many messages; wait a moment"
CHAT_AUDIO_TOO_LARGE = "the voice message is too long"
CHAT_AUDIO_TYPE = "this kind of audio is not supported"
CHAT_AUDIO_EMPTY = "the voice message is empty"

#: The cardthrowups that end a deal (Table.throw).
THROWS = ("resign",)


class TableError(ValueError):
  """A request the table refuses (bad seat, not allowed, wrong phase)."""


class Forbidden(TableError):
  """The token may not do this."""


def clean_lang(lang: Any) -> str:
  """One of LANGS; None (not given) is DEFAULT_LANG."""
  if lang is None:
    return DEFAULT_LANG
  if lang not in LANGS:
    raise TableError(f"unknown language {lang!r}")
  return lang


def clean_pro(pro: Any) -> bool:
  """Whether a table is opened as "Open table +" (None: no)."""
  if pro is None:
    return False
  if not isinstance(pro, bool):
    raise TableError("pro must be true or false")
  return pro


def clean_chat(text: Any) -> str:
  """A chat line: trimmed, control characters (line breaks too) made spaces,
  not empty and at most CHAT_MAX characters."""
  if not isinstance(text, str):
    raise TableError(CHAT_EMPTY)
  text = "".join(" " if ch < " " or "\x7f" <= ch < "\xa0" else ch for ch in text)
  text = text.strip()
  if not text:
    raise TableError(CHAT_EMPTY)
  if len(text) > CHAT_MAX:
    raise TableError(CHAT_TOO_LONG)
  return text


def clean_audio_type(mime: Any) -> str:
  """The MIME type of a voice clip, lower case without spaces (e.g.
  "audio/webm;codecs=opus"), if its base type is one of CHAT_AUDIO_TYPES."""
  if not isinstance(mime, str):
    raise TableError(CHAT_AUDIO_TYPE)
  mime = "".join(mime.lower().split())
  if mime.split(";")[0] not in CHAT_AUDIO_TYPES or len(mime) > 100:
    raise TableError(CHAT_AUDIO_TYPE)
  return mime


def clean_name(name: Any, what: str = "name") -> str:
  """A trimmed, non-empty name of at most NAME_MAX characters."""
  if not isinstance(name, str) or not name.strip():
    raise TableError(f"a {what} is required")
  name = " ".join(name.split())
  if len(name) > NAME_MAX:
    raise TableError(f"the {what} is longer than {NAME_MAX} characters")
  return name


@dataclasses.dataclass
class Seat:
  """One seat.

  Attributes:
    kind: "empty", "human" or "bot".
    name: the player's nickname or the bot's name (from BOT_NAMES).
    token: the human's seat token.
    bot: the bot's catalog name.
    user: the human's rating identity (rating.user_id) when logged in;
      None for a guest.
  """

  kind: str = "empty"
  name: str = ""
  token: Optional[str] = None
  bot: Optional[str] = None
  user: Optional[str] = None


@dataclasses.dataclass(eq=False)
class Listener:
  """One connection watching the table.

  Attributes:
    token: the token it connected with, or None (a spectator).
    send: sends one snapshot.
    reveal: the admin's all-cards view (sees every hand).
  """

  token: Optional[str]
  send: Callable[[dict], Awaitable[None]]
  reveal: bool = False


class Table:
  """A table (module doc).

  Attributes:
    id: the table id.
    name: its name.
    lang: the language its pages show ("it", "de" or "en").
    pro: opened with "Open table +": nobody is sent the card points and
      tricks of the deal until it is over; the players add them up themselves.
    phase: the life-cycle phase.
    seats: the four seats.
    match: the match, None before the first start.
    deal: the current (or last) deal.
    last_result: the last deal's result for the overlay, or None.
    waiting: the seats holding the next deal back ("Wait"), between deals.
  """

  def __init__(
      self,
      table_id: str,
      name: str,
      bots: dict,
      settings: config_lib.Settings,
      game: pyspiel.Game,
      rng: Optional[random.Random] = None,
      lang: Optional[str] = None,
      db: Any = None,
      pro: Optional[bool] = None,
  ):
    """`db`: the site's db.Db (users, ratings, the log); None: no ratings."""
    self.id = table_id
    self.name = clean_name(name, "table name")
    self.lang = clean_lang(lang)
    self.pro = clean_pro(pro)
    self.phase = "open"
    self.seats = [Seat() for _ in range(match_lib.NUM_SEATS)]
    self.match: Optional[match_lib.Match] = None
    self.deal: Optional[deal_lib.Deal] = None
    self.last_result: Optional[dict] = None
    self.waiting: set[int] = set()
    self.closed = False
    self._next_deal_at = 0.0  # time.monotonic() when the pause ends
    self._bots = bots
    self._settings = settings
    self._game = game
    self._rng = rng or random.Random()
    self._creator: Optional[str] = None
    self._listeners: set[Listener] = set()
    self._task: Optional[asyncio.Task] = None
    self._db = db
    self._match_id: Optional[str] = None
    # The lineups (identity per seat) seen during the current set.
    self._set_lineups: set[tuple[Optional[str], ...]] = set()
    self._chat: collections.deque[dict] = collections.deque(maxlen=CHAT_HISTORY)
    self._chat_times: dict[int, list[float]] = {}  # seat -> recent sends
    self._chat_id = 0
    self._clips: collections.OrderedDict[str, tuple[str, bytes]] = collections.OrderedDict()

  # -- who is who ------------------------------------------------------------

  def seat_of(self, token: Optional[str]) -> Optional[int]:
    """The seat a token holds, or None."""
    if not token:
      return None
    for i, s in enumerate(self.seats):
      if s.kind == "human" and s.token == token:
        return i
    return None

  def is_creator(self, token: Optional[str]) -> bool:
    return bool(token) and token == self._creator

  def _require_creator(self, token: Optional[str]) -> None:
    if not self.is_creator(token):
      raise Forbidden("only the table's creator may do that")

  def _seat(self, seat: Any) -> Seat:
    if not isinstance(seat, int) or not 0 <= seat < match_lib.NUM_SEATS:
      raise TableError(f"no seat {seat!r}")
    return self.seats[seat]

  def online(self, seat: int) -> bool:
    """Whether the seat's player has a connection open (bots always do)."""
    s = self.seats[seat]
    if s.kind == "bot":
      return True
    if s.kind != "human":
      return False
    return any(l.token == s.token for l in self._listeners)

  def identity(self, seat: int) -> Optional[str]:
    """The seat's rating identity: a user's, a bot kind's, or None (empty
    or a guest)."""
    s = self.seats[seat]
    if s.kind == "human":
      return s.user
    if s.kind == "bot" and s.bot in self._bots:
      return rating_lib.bot_id(s.bot)
    return None

  def lineup(self) -> tuple[Optional[str], ...]:
    """Every seat's identity."""
    return tuple(self.identity(i) for i in range(match_lib.NUM_SEATS))

  def pair_ratings(self) -> list[Optional[int]]:
    """Each pair's current rating, rounded; None when a seat has no
    identity (or there is no database)."""
    pairs = rating_lib.lineup_pairs(self.lineup())
    if self._db is None or pairs is None:
      return [None, None]
    return [round(self._db.rating(k)) for k in pairs]

  # -- seats -----------------------------------------------------------------

  def sit(
      self,
      seat: int,
      name: str,
      creator: bool = False,
      user: Optional[str] = None,
  ) -> str:
    """A human takes an empty seat; returns the new seat token.

    `user`: the username when logged in (then `name` is it); None: a guest,
    whose nickname may not be a registered username.
    """
    s = self._seat(seat)
    if s.kind != "empty":
      raise TableError(f"seat {seat} is taken")
    name = clean_name(name, "nickname")
    ident = None
    if user is not None:
      ident = rating_lib.user_id(user)
      if any(o.kind == "human" and o.user == ident for o in self.seats):
        raise TableError("you already have a seat at this table")
    elif self._db is not None and self._db.is_registered(name):
      raise TableError(NAME_HAS_ACCOUNT)
    token = secrets.token_urlsafe(16)
    self.seats[seat] = Seat("human", name, token, user=ident)
    if creator:
      self._creator = token
    self._changed()
    return token

  def set_bot(self, token: Optional[str], seat: int, bot: str) -> None:
    """The creator puts a bot into an empty seat, a bot's, or their own."""
    self._require_creator(token)
    s = self._seat(seat)
    if bot not in self._bots:
      raise TableError(f"no bot {bot!r}")
    if s.kind == "human" and s.token != token:
      raise TableError(f"seat {seat} has a player")
    self.seats[seat] = Seat("bot", self._bot_name(seat), None, bot)
    self.waiting.discard(seat)
    self._changed()

  def _bot_name(self, seat: int) -> str:
    """A random name from BOT_NAMES that no other seat uses."""
    taken = {s.name for i, s in enumerate(self.seats) if i != seat}
    free = [n for n in BOT_NAMES if n not in taken]
    return self._rng.choice(free or list(BOT_NAMES))

  def clear_seat(self, token: Optional[str], seat: int) -> None:
    """Empties a seat: the creator takes a bot out, or a player leaves."""
    s = self._seat(seat)
    if s.kind == "human" and s.token == token:
      pass  # a player leaves their own seat
    elif s.kind == "bot" and self.is_creator(token):
      pass
    else:
      raise Forbidden("you may not empty that seat")
    self.seats[seat] = Seat()
    self.waiting.discard(seat)
    self._changed()

  # -- play ------------------------------------------------------------------

  def start(self, token: Optional[str]) -> None:
    """The creator starts a match (open or match_over, all seats filled)."""
    self._require_creator(token)
    if self.phase not in ("open", "match_over"):
      raise TableError("a match is already running")
    if any(s.kind == "empty" for s in self.seats):
      raise TableError("every seat must be filled first")
    self.match = match_lib.Match(dealer=self._rng.randrange(4))
    self.last_result = None
    self._match_id = secrets.token_urlsafe(6)
    self._set_lineups = set()
    self._new_deal()

  def _new_deal(self) -> None:
    self._set_lineups.add(self.lineup())
    self.deal = deal_lib.Deal(self._game, self.match.dealer, self._rng)
    self.phase = "playing"
    self.waiting.clear()
    self._changed()

  def wait(self, token: Optional[str], on: Any) -> None:
    """The token's seat holds the next deal back (on) or lets it come (off).

    Only between deals (deal_over). The next deal starts once the pause is
    over and no online seat waits: when the last one lets go after the
    pause, at once.
    """
    seat = self.seat_of(token)
    if seat is None:
      raise Forbidden("you have no seat at this table")
    if not isinstance(on, bool):
      raise TableError("wait is true or false")
    if self.phase != "deal_over":
      raise TableError("no deal has just ended")
    if on:
      self.waiting.add(seat)
    else:
      self.waiting.discard(seat)
    self._changed()

  def _holding(self) -> list[int]:
    """The seats that hold the next deal back: waiting and online."""
    return sorted(s for s in self.waiting if self.online(s))

  def act(self, token: Optional[str], action: Any) -> None:
    """The token's seat plays `action` in the current deal."""
    seat = self.seat_of(token)
    if seat is None:
      raise Forbidden("you have no seat at this table")
    if self.phase != "playing":
      raise TableError("no deal is in progress")
    if not isinstance(action, int):
      raise TableError("an action is an integer")
    try:
      self.deal.apply(seat, action, by=self.seats[seat].name)
    except deal_lib.DealError as e:
      raise TableError(str(e)) from e
    self._changed()

  def throw(self, token: Optional[str], kind: Any) -> None:
    """The token's seat throws its cards: "resign".

    The same checks as act(), but not only on the seat's turn
    (docs/cardthrowup.md; deal.Deal.resign). The deal is then over; the
    driver records it.
    """
    seat = self.seat_of(token)
    if seat is None:
      raise Forbidden("you have no seat at this table")
    if self.phase != "playing":
      raise TableError("no deal is in progress")
    if kind not in THROWS:
      raise TableError(f"a throw is one of {', '.join(THROWS)}")
    try:
      self.deal.resign(seat)
    except deal_lib.DealError as e:
      raise TableError(str(e)) from e
    self._changed()

  def flag(self, token: Optional[str], on: Any) -> None:
    """The token's seat flags the current deal for the admin to look at
    (on), or takes its flag back (off): while it is played, and after it
    ended until the next one starts. Any seated player may flag; only the
    admin sees the flagged deals (the lobby's Deal log, db.Db.deal_list;
    /deal/<match>/<number>).
    """
    seat = self.seat_of(token)
    if seat is None:
      raise Forbidden("you have no seat at this table")
    if not isinstance(on, bool):
      raise TableError("flag is true or false")
    if self.deal is None or self.match is None:
      raise TableError("no deal to flag")
    self.deal.flag(seat, on)
    logged = self.phase in ("deal_over", "match_over") and self.match.deals
    if logged and self._db is not None:
      # Already logged: change the logged deal too.
      self._db.flag_deal(self._match_id, self.match.deals[-1].number,
                         sorted(self.deal.flagged))
    self._changed()

  def deal_ref(self) -> Optional[dict]:
    """Where the current (or last) deal is, or will be, in the deal log:
    {"match", "number"} (/deal/<match>/<number>); None before a match."""
    if self.match is None or self.deal is None:
      return None
    done = len(self.match.deals)
    logged = self.phase in ("deal_over", "match_over") and done
    return {"match": self._match_id, "number": done if logged else done + 1}

  def show(self, token: Optional[str]) -> None:
    """The token's seat shows its hand to the two opponents.

    During the card play, once per deal, also out of turn
    (docs/cardthrowup.md; deal.Deal.show). Play goes on.
    """
    seat = self.seat_of(token)
    if seat is None:
      raise Forbidden("you have no seat at this table")
    if self.phase != "playing":
      raise TableError("no deal is in progress")
    try:
      self.deal.show(seat)
    except deal_lib.DealError as e:
      raise TableError(str(e)) from e
    self._changed()

  def _finish_deal(self) -> None:
    res = self.deal.result()
    throw = None
    if res["throw"] is not None:
      t = res["throw"]
      throw = {
          "kind": t["kind"],
          "seat": self.deal.table_seat(t["seat"]),
          "text": t["text"],
      }
    need_before = list(self.match.need)
    out = self.match.record(
        res["returns"], res["contract"], res["declarer"], res["flecks"], throw
    )
    self._log_deal(out["deal"], need_before)
    self._set_lineups.add(self.lineup())
    self.last_result = {
        "deal": out["deal"].to_json(),
        "setWinner": out["set_winner"],
        "matchWinner": out["match_winner"],
        "rating": None,
    }
    if out["set_winner"] is not None:
      self.last_result["rating"] = self._rate_set(
          out["deal"].set_number, out["set_winner"]
      )
      self._set_lineups = set()
    self.phase = "match_over" if out["match_winner"] is not None else "deal_over"
    self.waiting.clear()
    self._next_deal_at = time.monotonic() + self._settings.deal_pause
    self._changed()

  def _log_deal(self, result: match_lib.DealResult, need_before: list) -> None:
    """Writes the finished deal to the deal log (db.Db.record_deal)."""
    if self._db is None:
      return
    try:
      self._db.record_deal({
          "match": self._match_id,
          "table": self.name,
          "players": [
              {"name": s.name, "kind": s.kind, "bot": s.bot}
              for s in self.seats
          ],
          "needBefore": need_before,
          **result.to_json(),
          **self.deal.log(),
      })
    except Exception as e:  # pylint: disable=broad-except
      print(f"The deal log failed: {e!r}", flush=True)  # never stop the game

  def _rate_set(self, set_number: int, winner: int) -> Optional[dict]:
    """Logs the set that just ended and rates it when it counts.

    Returns what the result overlay shows: {"rated", "unrated" (why not,
    or None), "before": [r0, r1], "after": [r0, r1]} (ratings rounded;
    None without a rating), or None without a database.
    """
    if self._db is None:
      return None
    lineup = self.lineup()
    pairs = rating_lib.lineup_pairs(lineup)
    if any(None in l for l in self._set_lineups):
      unrated = UNRATED_GUEST
    elif len(self._set_lineups) > 1:
      unrated = UNRATED_SEATS
    elif pairs is None:
      unrated = UNRATED_GUEST
    elif pairs[0] == pairs[1]:
      unrated = UNRATED_SAME_PAIR
    else:
      unrated = None
    entry = self._db.record_set({
        "match": self._match_id,
        "table": self.name,
        "set": set_number,
        "players": [
            {"name": s.name, "kind": s.kind if s.kind != "human" or s.user
             else "guest", "id": lineup[i]}
            for i, s in enumerate(self.seats)
        ],
        "deals": [
            d.to_json() for d in self.match.deals if d.set_number == set_number
        ],
        "winner": winner,
        "sets": list(self.match.sets),
        "pairs": list(pairs) if unrated is None else None,
        "unrated": unrated,
    })
    r = entry["ratings"]
    return {
        "rated": r is not None,
        "unrated": unrated,
        "before": [round(x) for x in r["before"]] if r else None,
        "after": [round(x) for x in r["after"]] if r else None,
    }

  async def _drive(self) -> None:
    """Plays bot moves and moves between deals until a human must act."""
    while not self.closed:
      if self.phase == "deal_over":
        if self._holding():
          return  # wait() (or a waiting player leaving) wakes us
        delay = self._next_deal_at - time.monotonic()
        if delay > 0:
          await asyncio.sleep(delay)
          continue  # look again: someone may have pressed Wait meanwhile
        self._new_deal()
        continue
      if self.phase != "playing":
        return
      deal = self.deal
      if deal.is_over:
        self._finish_deal()
        continue
      seat = deal.to_move()
      s = self.seats[seat]
      if s.kind == "human":
        await self._judge_fleck(deal, seat)
      if s.kind != "bot":
        return  # a human (or an empty seat) must act; act() wakes us
      await asyncio.sleep(self._settings.bot_delay)
      if self.closed or self.deal is not deal or deal.to_move() != seat:
        continue
      s = self.seats[seat]
      if s.kind != "bot":
        continue
      bot = self._bots[s.bot]
      moves = len(deal.state.history())
      explain = getattr(bot, "choose_explained", None)
      if explain is None:
        explain = lambda *a, bot=bot: (bot.choose(*a), None)  # noqa: E731
      action, why = await asyncio.to_thread(
          explain, deal.state.clone(), deal.game_seat(seat), self.set_need()
      )
      if (
          self.deal is not deal
          or deal.is_over
          or len(deal.state.history()) != moves
      ):
        continue  # the table moved on meanwhile (a move, a throw)
      if self.seats[seat].kind != "bot":
        continue
      deal.apply(seat, action, by=f"bot {s.bot}", why=why)
      self._changed()

  async def _judge_fleck(self, deal: deal_lib.Deal, seat: int) -> None:
    """Before a human bids: the chance their pair wins the Normal game, for
    the Fleck button (Deal.fleck_chance), judged once per position by
    bots.fleck_advisor in a worker thread."""
    moves = len(deal.state.history())
    if moves in deal.fleck_chance or view_lib.FLECK_ACTION not in deal.state.legal_actions():
      return
    advisor = bots_lib.fleck_advisor(self._bots)
    if advisor is None:
      deal.fleck_chance[moves] = None
      return
    try:
      chance = await asyncio.to_thread(
          advisor.normal_chance, deal.state.clone(), deal.game_seat(seat),
          self.set_need(),
      )
    except Exception as e:  # pylint: disable=broad-except
      print(f"Fleck chance failed: {e!r}", flush=True)
      chance = None
    deal.fleck_chance[moves] = chance
    if self.deal is deal and chance is not None:
      self._changed()

  def set_need(self) -> Optional[tuple[int, int]]:
    """Points each game partnership still needs in the set (bots' view).

    Game partnership 0 is game seats 0 and 2 (the Caller's); it is the table
    pair of the Caller, which changes with the dealer. None without a deal.
    """
    if self.match is None or self.deal is None:
      return None
    caller_pair = match_lib.pair_of(match_lib.table_seat(0, self.deal.dealer))
    need = self.match.need
    return (need[caller_pair], need[1 - caller_pair])

  def _wake(self) -> None:
    if self.closed:
      return
    if self._task is None or self._task.done():
      try:
        loop = asyncio.get_running_loop()
      except RuntimeError:
        return  # no loop (plain unit use): nothing to drive
      self._task = loop.create_task(self._drive())

  def close(self, token: Optional[str], *, by_admin: bool = False) -> None:
    """Closes the table for everyone: its creator, or the admin (`by_admin`,
    checked by the caller), e.g. for a table left open by players gone."""
    if not by_admin:
      self._require_creator(token)
    self.closed = True
    self.phase = "closed"
    self._changed()

  # -- views -----------------------------------------------------------------

  def summary(self) -> dict:
    """The lobby's line for this table (no hidden information)."""
    return {
        "id": self.id,
        "name": self.name,
        "lang": self.lang,
        "pro": self.pro,
        "phase": self.phase,
        "seats": [self._seat_json(i, None) for i in range(4)],
        "need": list(self.match.need) if self.match else None,
        "sets": list(self.match.sets) if self.match else None,
        "ratings": self._shown_ratings(),
    }

  def _ratings_hidden(self) -> bool:
    """Whether the admin hid the ratings (db.Db.show_ratings)."""
    return self._db is not None and not self._db.show_ratings

  def _shown_ratings(self) -> list[Optional[int]]:
    """pair_ratings(), or no ratings while the admin hides them."""
    return [None, None] if self._ratings_hidden() else self.pair_ratings()

  def _shown_result(self) -> Optional[dict]:
    """last_result, without the set's rating change while ratings are
    hidden (the set is rated all the same)."""
    if self.last_result is None or not self._ratings_hidden():
      return self.last_result
    return {**self.last_result, "rating": None}

  def _seat_json(self, i: int, token: Optional[str]) -> dict:
    s = self.seats[i]
    return {
        "kind": s.kind,
        "name": s.name,
        "bot": s.bot,
        "botLabel": self._bots[s.bot].label if s.bot in self._bots else None,
        "online": self.online(i),
        "you": s.kind == "human" and token is not None and s.token == token,
        "account": s.kind == "human" and s.user is not None,
    }

  def _frame(self, seat: Optional[int], reveal: bool) -> Optional[dict]:
    """The deal as `seat` may see it; a pro table's has no score or tricks
    until the deal is over."""
    if self.deal is None:
      return None
    frame = self.deal.frame(seat, reveal)
    if self.pro and not self.deal.is_over:
      frame["presentation"]["view"].update(score=None, tricks=None)
    return frame

  def snapshot(self, token: Optional[str], reveal: bool = False) -> dict:
    """Everything the holder of `token` (None: a spectator) may see.

    `reveal`: the admin's all-cards view, which sees every hand (a token
    is ignored there).
    """
    seat = None if reveal else self.seat_of(token)
    if reveal:
      token = None
    return {
        "type": "table",
        "id": self.id,
        "name": self.name,
        "lang": self.lang,
        "pro": self.pro,
        "phase": self.phase,
        "you": seat,
        "isCreator": self.is_creator(token),
        "seats": [self._seat_json(i, token) for i in range(4)],
        "match": self.match.to_json() if self.match else None,
        # The deal log's address of this match's deals (/deal/<id>/<n>).
        "matchId": self._match_id if self._db is not None else None,
        "dealRef": self.deal_ref() if self._db is not None else None,
        "flagged": (seat is not None and self.deal is not None
                    and seat in self.deal.flagged),
        "ratings": self._shown_ratings(),
        "dealer": self.deal.dealer if self.deal else None,
        "toMove": self.deal.to_move() if self.deal else None,
        "frame": self._frame(seat, reveal),
        "reveal": reveal,
        "lastResult": self._shown_result(),
        "waiting": self._holding() if self.phase == "deal_over" else [],
        "bots": [{"name": b.name, "label": b.label} for b in self._bots.values()],
    }

  # -- chat ------------------------------------------------------------------

  def chat(self, token: Optional[str], text: Any, now: Optional[float] = None) -> dict:
    """Sends a chat line from the human seated with `token` to everyone
    watching (module doc). Returns the message sent.

    Raises:
      Forbidden: no human seat holds `token` (spectators, the admin's view).
      TableError: an empty or too long line, or too many lines too fast.
    """
    seat = self.chat_seat(token)
    text = clean_chat(text)
    self._chat_allow(seat, now)
    return self._chat_post(seat, {"text": text})

  def chat_audio(
      self,
      token: Optional[str],
      data: bytes,
      mime: Any,
      seconds: Any,
      now: Optional[float] = None,
  ) -> dict:
    """Sends a voice clip from the human seated with `token` (module doc):
    `data` as recorded, of MIME type `mime`, `seconds` long (as the
    browser measured it). Returns the message sent.

    Raises:
      Forbidden: no human seat holds `token`.
      TableError: no data, too large, an unknown type, or too fast.
    """
    seat = self.chat_seat(token)
    mime = clean_audio_type(mime)
    if not data:
      raise TableError(CHAT_AUDIO_EMPTY)
    if len(data) > CHAT_AUDIO_MAX_BYTES:
      raise TableError(CHAT_AUDIO_TOO_LARGE)
    try:
      seconds = float(seconds)
    except (TypeError, ValueError):
      seconds = 0.0
    if seconds != seconds or seconds > CHAT_AUDIO_SECONDS + 1:  # NaN, too long
      raise TableError(CHAT_AUDIO_TOO_LARGE)
    seconds = max(0.0, seconds)
    self._chat_allow(seat, now)
    clip = secrets.token_urlsafe(12)
    self._clips[clip] = (mime, bytes(data))
    while len(self._clips) > CHAT_AUDIO_KEEP:
      self._clips.popitem(last=False)
    return self._chat_post(
        seat,
        {"text": "", "audio": {"clip": clip, "mime": mime, "seconds": round(seconds, 1)}},
    )

  def clip(self, clip: str) -> Optional[tuple[str, bytes]]:
    """A kept voice clip: (MIME type, bytes), or None."""
    return self._clips.get(clip)

  def chat_seat(self, token: Optional[str]) -> int:
    """The human seat `token` holds; Forbidden for anyone else."""
    seat = self.seat_of(token)
    if seat is None or self.seats[seat].kind != "human":
      raise Forbidden(CHAT_ONLY_SEATED)
    return seat

  def _chat_allow(self, seat: int, now: Optional[float]) -> None:
    """Counts a chat line from `seat`; TableError when it sends too fast."""
    now = time.monotonic() if now is None else now
    recent = [t for t in self._chat_times.get(seat, ()) if now - t < CHAT_WINDOW]
    if len(recent) >= CHAT_BURST:
      self._chat_times[seat] = recent
      raise TableError(CHAT_TOO_FAST)
    self._chat_times[seat] = recent + [now]

  def _chat_post(self, seat: int, content: dict) -> dict:
    """Keeps a chat line and pushes it to every connection."""
    self._chat_id += 1
    message = {
        "id": self._chat_id,
        "seat": seat,
        "name": self.seats[seat].name,
        **content,
        "at": time.time(),
    }
    self._chat.append(message)
    self._push({"type": "chat", "message": message})
    return message

  def chat_log(self) -> list[dict]:
    """The last CHAT_HISTORY chat lines, oldest first."""
    return list(self._chat)

  def _push(self, payload: dict) -> None:
    """Sends the same `payload` to every connection (no snapshot)."""
    try:
      loop = asyncio.get_running_loop()
    except RuntimeError:
      return
    for l in list(self._listeners):
      loop.create_task(self._send_payload(l, payload))

  async def _send_payload(self, listener: Listener, payload: dict) -> None:
    try:
      await listener.send(payload)
    except Exception:  # pylint: disable=broad-except
      self._listeners.discard(listener)

  # -- connections -----------------------------------------------------------

  async def attach(self, listener: Listener) -> None:
    self._listeners.add(listener)
    self._changed()
    if self._chat:
      await self._send_payload(listener, {"type": "chatLog", "messages": self.chat_log()})

  def detach(self, listener: Listener) -> None:
    self._listeners.discard(listener)
    self._changed()

  def _changed(self) -> None:
    """Pushes a snapshot to every connection and wakes the driver."""
    try:
      loop = asyncio.get_running_loop()
    except RuntimeError:
      loop = None
    if loop is not None:
      for l in list(self._listeners):
        loop.create_task(self._send(l))
    self._wake()

  async def _send(self, listener: Listener) -> None:
    try:
      await listener.send(self.snapshot(listener.token, listener.reveal))
    except Exception:  # pylint: disable=broad-except
      self._listeners.discard(listener)
