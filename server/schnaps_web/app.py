"""The web app: the lobby and table API, a WebSocket per table, the client.

REST (JSON; a seat token goes in the X-Seat-Token header, a logged-in
device's key in X-User-Key):

  POST   /api/accounts                      {username, password} -> {username, key}
  POST   /api/login                         {username, password} -> {username, key}
         (both: 429 after settings.login_rate requests from one address
         in 60 seconds, when login_rate is set)
  GET    /api/me                            (X-User-Key) -> {username}
  POST   /api/logout                        (X-User-Key) forget this device
  GET    /api/admin/database                (X-User-Key of "admin") the whole
         database, an SQLite file to save (db.export_file)
  PUT    /api/admin/database                (X-User-Key of "admin", body: an
         SQLite file, at most MAX_DATABASE_UPLOAD bytes) replace the whole
         database; the old one goes to backups/ -> {users, pairs, sets}
         (400: not a database of this site; 403: not the admin)
  GET    /api/admin/users                   (admin) [{username, created}]
  POST   /api/admin/users/{name}/password   (admin) a new random password for
         that account, its devices logged out -> {username, password}
  DELETE /api/admin/tables/{id}             (admin) close any table, e.g. one
         its players left open
  PUT    /api/admin/settings                (admin) {showRatings} -> the
         settings: hide or show the ratings to players (they are kept and
         updated either way)
  GET    /api/settings                      {showRatings}
  GET    /api/ratings                       the rated pairs, best first (none
         while hidden, except with the admin's X-User-Key)
  GET    /api/deals?flagged=1&limit=<n>&offset=<k>   (admin) logged deals,
                                            newest first, as summaries
                                            (Db.deal_list): {deals, more}
  GET    /api/deal-sets?flagged=1&limit=<n>&offset=<k>   (admin) the logged
                                            deals grouped by set, newest
                                            first (Db.set_list): {sets, more}
  GET    /api/deal-sets/{match}/{set}       (admin) a set's logged deals, in
                                            order (Db.set_deals)
  GET    /api/deals/{match}/{number}        (admin) one logged deal, whole
                                            (the page /deal/<match>/<number>)
  GET    /api/bots                          the bot catalog
  GET    /api/tables                        the lobby's tables
  POST   /api/tables                        {name, player, seat} -> {id, token}
  POST   /api/tables/{id}/seats/{n}         {player} -> {token}: take a seat

Creating a table or taking a seat with X-User-Key sits down as that user
(no "player" needed); without it, as a guest with the nickname "player".
A key the database does not know is refused (401), so the client can
forget it.
  PUT    /api/tables/{id}/seats/{n}/bot     {bot}: the creator seats a bot
  DELETE /api/tables/{id}/seats/{n}         empty a seat (own, or a bot)
  POST   /api/tables/{id}/start             the creator starts a match
  POST   /api/tables/{id}/actions           {action}: play a move
  POST   /api/tables/{id}/throw             {kind}: "resign"
  POST   /api/tables/{id}/show              show your hand to the opponents
  POST   /api/tables/{id}/flag              {on}: flag the current deal to
                                            look at later (deal log)
  POST   /api/tables/{id}/wait              {on}: hold the next deal back
  DELETE /api/tables/{id}                   the creator closes the table
  POST   /api/tables/{id}/chat/audio?seconds=<s>   (body: the recorded clip,
         Content-Type its MIME type, at most table.CHAT_AUDIO_MAX_BYTES) a
         voice message from the seat: stored as sent and announced on the
         socket like a chat line, with "audio": {clip, mime, seconds}
  GET    /api/tables/{id}/chat/audio/{clip} the clip's bytes (404 once the
         table no longer keeps it)

WebSocket /ws/tables/{id}?token=...: the table's snapshot (table.snapshot)
on connect and after every change, as seen by that token (no token: a
spectator). With ?admin=<the admin's device key> instead it is a read-only
view with every hand shown (a key that is not the admin's gets the plain
spectator view).

The client may send on that socket "ping" (keep-alive, ignored) and
{"type": "chat", "text": "..."}: a chat line from the token's seat
(table.Table.chat), pushed to every connection as {"type": "chat",
"message": {id, seat, name, text, at}}. A refused line comes back to the
sender only, as {"type": "chatError", "error": "..."}. A new connection
gets the recent lines first, as {"type": "chatLog", "messages": [...]}.

Everything else serves the built client (client/dist), with index.html for
the client's own routes.

  python -m schnaps_web.app        # serve
"""

import asyncio
import json
import mimetypes
import os
import time
from typing import Any, Callable, Optional

import fastapi
from fastapi import responses
from fastapi import staticfiles

from schnaps_web import bots as bots_lib
from schnaps_web import config as config_lib
from schnaps_web import db as db_lib
from schnaps_web import lobby as lobby_lib
from schnaps_web import table as table_lib

#: The 429 message (the client translates it: errTooManyAttempts).
TOO_MANY_ATTEMPTS = "too many attempts; try again in a minute"

#: The 403 message of the admin calls (the client translates it: errNotAdmin).
ONLY_ADMIN = "only the admin may do this"

#: The largest database file the admin may upload (deploy/Caddyfile allows
#: the same on that path).
MAX_DATABASE_UPLOAD = 100 * 1024 * 1024


class RateLimit:
  """At most `per_minute` hits per client address in any 60 seconds.

  Args:
    per_minute: the limit; 0 or less: no limit.
    clock: seconds, monotonic (tests pass their own).
  """

  WINDOW = 60.0
  #: Addresses kept before old ones are dropped (a bound on memory).
  MAX_ADDRESSES = 10_000

  def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic):
    self._limit = per_minute
    self._clock = clock
    self._hits: dict[str, list[float]] = {}

  def allow(self, who: str) -> bool:
    """Counts a hit from `who`; False when it is over the limit."""
    if self._limit <= 0:
      return True
    now = self._clock()
    hits = [t for t in self._hits.get(who, ()) if now - t < self.WINDOW]
    allowed = len(hits) < self._limit
    if allowed:
      hits.append(now)
    self._hits[who] = hits
    if len(self._hits) > self.MAX_ADDRESSES:
      self._hits = {
          k: v for k, v in self._hits.items()
          if v and now - v[-1] < self.WINDOW
      }
    return allowed


def create_app(
    settings: Optional[config_lib.Settings] = None,
    bots: Optional[dict] = None,
) -> fastapi.FastAPI:
  """The app.

  Args:
    settings: the settings (default: config.from_env()).
    bots: the bot catalog (default: bots.make_bots, which loads the Basic
      and, when built, the Large and 2a players, plus the Napoli search bot,
      or only those settings.bots names).

  Returns:
    The FastAPI app.
  """
  settings = settings or config_lib.from_env()
  if bots is None:
    bots = bots_lib.make_bots(
        settings.basic_model_dir,
        settings.large_model_dir,
        settings.mixed_model_dir,
        search_samples=settings.search_samples,
        only=settings.bots,
    )
  lobby = lobby_lib.Lobby(bots, settings)
  app = fastapi.FastAPI(title="Schnaps")
  app.state.lobby = lobby

  def table_of(table_id: str) -> table_lib.Table:
    try:
      return lobby.get(table_id)
    except KeyError:
      raise fastapi.HTTPException(404, "no such table") from None

  db = lobby.db

  def guarded(fn, *args, **kwargs):
    try:
      return fn(*args, **kwargs)
    except table_lib.Forbidden as e:
      raise fastapi.HTTPException(403, str(e)) from None
    except (table_lib.TableError, db_lib.AccountError) as e:
      raise fastapi.HTTPException(400, str(e)) from None

  def body_field(body: Any, key: str):
    if not isinstance(body, dict) or key not in body:
      raise fastapi.HTTPException(400, f"missing {key!r}")
    return body[key]

  def user_of(key: Optional[str]) -> Optional[str]:
    """The username of a device key; None without one; 401 if unknown."""
    if not key:
      return None
    user = db.user_of_key(key)
    if user is None:
      raise fastapi.HTTPException(401, "unknown account; log in again")
    return user

  def player_of(body: Any, key: Optional[str]) -> tuple[str, Optional[str]]:
    """(name, username or None): the user of the key, else the nickname."""
    user = user_of(key)
    if user is not None:
      return user, user
    return body_field(body, "player"), None

  limit = RateLimit(settings.login_rate)

  async def account_call(request: fastapi.Request, fn, body: Any):
    """Rate-limits, then runs a register/login call off the event loop
    (its PBKDF2 hash takes a while; the tables keep going meanwhile)."""
    if not limit.allow(request.client.host if request.client else "?"):
      raise fastapi.HTTPException(429, TOO_MANY_ATTEMPTS)
    username = body_field(body, "username")
    password = body_field(body, "password")
    return await asyncio.to_thread(guarded, fn, username, password)

  @app.post("/api/accounts")
  async def register(request: fastapi.Request, body: dict = fastapi.Body(...)):
    name, key = await account_call(request, db.register, body)
    return {"username": name, "key": key}

  @app.post("/api/login")
  async def login(request: fastapi.Request, body: dict = fastapi.Body(...)):
    name, key = await account_call(request, db.login, body)
    return {"username": name, "key": key}

  @app.get("/api/me")
  async def me(x_user_key: Optional[str] = fastapi.Header(None)):
    user = user_of(x_user_key)
    if user is None:
      raise fastapi.HTTPException(401, "unknown account; log in again")
    return {"username": user}

  @app.post("/api/logout")
  async def logout(x_user_key: Optional[str] = fastapi.Header(None)):
    db.logout(x_user_key)
    return {"ok": True}

  def admin_of(key: Optional[str]) -> str:
    """The admin's username; 401 without a known key, 403 for others."""
    user = user_of(key)
    if user is None:
      raise fastapi.HTTPException(401, "unknown account; log in again")
    if not db.is_admin(user):
      raise fastapi.HTTPException(403, ONLY_ADMIN)
    return user

  @app.get("/api/admin/database")
  async def download_database(x_user_key: Optional[str] = fastapi.Header(None)):
    admin_of(x_user_key)
    data = await asyncio.to_thread(db.export_file)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    return responses.Response(
        data,
        media_type="application/vnd.sqlite3",
        headers={
            "Content-Disposition": f'attachment; filename="schnaps-{stamp}.db"',
            "Cache-Control": "no-store",
        },
    )

  @app.put("/api/admin/database")
  async def upload_database(
      request: fastapi.Request, x_user_key: Optional[str] = fastapi.Header(None)
  ):
    admin_of(x_user_key)
    chunks, size = [], 0
    async for chunk in request.stream():
      size += len(chunk)
      if size > MAX_DATABASE_UPLOAD:
        raise fastapi.HTTPException(413, "the file is too large")
      chunks.append(chunk)
    try:
      counts = await asyncio.to_thread(db.replace_file, b"".join(chunks))
    except db_lib.DatabaseFileError as e:
      raise fastapi.HTTPException(400, str(e)) from None
    print(f"Database replaced by the admin; the old one is in {counts['backup']}",
          flush=True)
    return {k: counts[k] for k in ("users", "pairs", "sets")}

  @app.get("/api/admin/users")
  async def list_users(x_user_key: Optional[str] = fastapi.Header(None)):
    admin_of(x_user_key)
    return db.users()

  @app.post("/api/admin/users/{username}/password")
  async def reset_password(
      username: str, x_user_key: Optional[str] = fastapi.Header(None)
  ):
    admin_of(x_user_key)
    name, password = await asyncio.to_thread(guarded, db.reset_password, username)
    return {"username": name, "password": password}

  @app.delete("/api/admin/tables/{table_id}")
  async def admin_close_table(
      table_id: str, x_user_key: Optional[str] = fastapi.Header(None)
  ):
    admin_of(x_user_key)
    table = table_of(table_id)
    table.close(None, by_admin=True)
    print(f"Table {table.name!r} ({table_id}) closed by the admin", flush=True)
    return {"ok": True}

  @app.get("/api/settings")
  async def site_settings():
    return _settings_json(db)

  @app.put("/api/admin/settings")
  async def change_settings(
      body: dict = fastapi.Body(...),
      x_user_key: Optional[str] = fastapi.Header(None),
  ):
    admin_of(x_user_key)
    show = body.get("showRatings")
    if show is not None:
      if not isinstance(show, bool):
        raise fastapi.HTTPException(400, "showRatings must be true or false")
      db.set_setting("show_ratings", show)
      print(f"Ratings {'shown' if show else 'hidden'} by the admin", flush=True)
    return _settings_json(db)

  _add_ratings(app, db)
  _add_deals(app, db)

  @app.get("/api/bots")
  async def list_bots():
    return [{"name": b.name, "label": b.label} for b in bots.values()]

  @app.get("/api/tables")
  async def list_tables():
    return lobby.summaries()

  @app.post("/api/tables")
  async def create_table(
      body: dict = fastapi.Body(...),
      x_user_key: Optional[str] = fastapi.Header(None),
  ):
    player, user = player_of(body, x_user_key)
    table, token = guarded(
        lobby.create,
        body_field(body, "name"),
        player,
        body.get("seat", 0),
        body.get("lang"),
        user,
        body.get("pro"),
    )
    return {"id": table.id, "token": token}

  @app.post("/api/tables/{table_id}/seats/{seat}")
  async def take_seat(
      table_id: str,
      seat: int,
      body: dict = fastapi.Body(...),
      x_user_key: Optional[str] = fastapi.Header(None),
  ):
    table = table_of(table_id)
    player, user = player_of(body, x_user_key)
    return {"token": guarded(table.sit, seat, player, user=user)}

  @app.put("/api/tables/{table_id}/seats/{seat}/bot")
  async def seat_bot(
      table_id: str,
      seat: int,
      body: dict = fastapi.Body(...),
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    table = table_of(table_id)
    guarded(table.set_bot, x_seat_token, seat, body_field(body, "bot"))
    return {"ok": True}

  @app.delete("/api/tables/{table_id}/seats/{seat}")
  async def empty_seat(
      table_id: str,
      seat: int,
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    guarded(table_of(table_id).clear_seat, x_seat_token, seat)
    return {"ok": True}

  @app.post("/api/tables/{table_id}/start")
  async def start(table_id: str, x_seat_token: Optional[str] = fastapi.Header(None)):
    guarded(table_of(table_id).start, x_seat_token)
    return {"ok": True}

  @app.post("/api/tables/{table_id}/actions")
  async def act(
      table_id: str,
      body: dict = fastapi.Body(...),
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    guarded(table_of(table_id).act, x_seat_token, body_field(body, "action"))
    return {"ok": True}

  @app.post("/api/tables/{table_id}/throw")
  async def throw(
      table_id: str,
      body: dict = fastapi.Body(...),
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    guarded(table_of(table_id).throw, x_seat_token, body_field(body, "kind"))
    return {"ok": True}

  @app.post("/api/tables/{table_id}/show")
  async def show(table_id: str, x_seat_token: Optional[str] = fastapi.Header(None)):
    guarded(table_of(table_id).show, x_seat_token)
    return {"ok": True}

  @app.post("/api/tables/{table_id}/flag")
  async def flag(
      table_id: str,
      body: dict = fastapi.Body(...),
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    guarded(table_of(table_id).flag, x_seat_token, body_field(body, "on"))
    return {"ok": True}

  @app.post("/api/tables/{table_id}/wait")
  async def wait(
      table_id: str,
      body: dict = fastapi.Body(...),
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    guarded(table_of(table_id).wait, x_seat_token, body_field(body, "on"))
    return {"ok": True}

  @app.post("/api/tables/{table_id}/chat/audio")
  async def chat_audio(
      request: fastapi.Request,
      table_id: str,
      seconds: float = 0.0,
      x_seat_token: Optional[str] = fastapi.Header(None),
  ):
    table = table_of(table_id)
    guarded(table.chat_seat, x_seat_token)
    chunks, size = [], 0
    async for chunk in request.stream():
      size += len(chunk)
      if size > table_lib.CHAT_AUDIO_MAX_BYTES:
        raise fastapi.HTTPException(413, table_lib.CHAT_AUDIO_TOO_LARGE)
      chunks.append(chunk)
    message = guarded(
        table.chat_audio,
        x_seat_token,
        b"".join(chunks),
        request.headers.get("content-type"),
        seconds,
    )
    return {"id": message["id"]}

  @app.get("/api/tables/{table_id}/chat/audio/{clip}")
  async def chat_clip(table_id: str, clip: str):
    found = table_of(table_id).clip(clip)
    if found is None:
      raise fastapi.HTTPException(404, "the voice message is gone")
    mime, data = found
    return responses.Response(
        data, media_type=mime, headers={"Cache-Control": "private, max-age=3600"}
    )

  @app.delete("/api/tables/{table_id}")
  async def close(table_id: str, x_seat_token: Optional[str] = fastapi.Header(None)):
    guarded(table_of(table_id).close, x_seat_token)
    return {"ok": True}

  _add_socket(app, lobby)
  _add_client(app, settings)
  return app


def _settings_json(db: db_lib.Db) -> dict:
  """The site settings as the client reads them."""
  return {"showRatings": db.show_ratings}


def _add_ratings(app: fastapi.FastAPI, db: db_lib.Db) -> None:
  """GET /api/ratings: every rated pair, best first (db.Db.standings); none
  while the admin hides the ratings, except for the admin."""

  @app.get("/api/ratings")
  async def ratings(x_user_key: Optional[str] = fastapi.Header(None)):
    if not db.show_ratings and not db.is_admin(db.user_of_key(x_user_key)):
      return []
    return db.standings()


def _add_deals(app: fastapi.FastAPI, db: db_lib.Db) -> None:
  """GET /api/deals and /api/deals/{match}/{number}: the deal log (db.py),
  for the admin only."""

  def only_admin(key: Optional[str]) -> None:
    user = db.user_of_key(key)
    if user is None:
      raise fastapi.HTTPException(401, "unknown account; log in again")
    if not db.is_admin(user):
      raise fastapi.HTTPException(403, ONLY_ADMIN)

  @app.get("/api/deals")
  async def deals(flagged: bool = False, player: Optional[str] = None,
                  limit: int = 50, offset: int = 0,
                  x_user_key: Optional[str] = fastapi.Header(None)):
    only_admin(x_user_key)
    # One more than asked: whether there is a next page.
    found = db.deal_list(limit + 1, flagged=flagged, player=player, offset=offset)
    return {"deals": found[:limit], "more": len(found) > limit}

  @app.get("/api/deal-sets")
  async def deal_sets(flagged: bool = False, limit: int = 50, offset: int = 0,
                      x_user_key: Optional[str] = fastapi.Header(None)):
    only_admin(x_user_key)
    found = db.set_list(limit + 1, flagged=flagged, offset=offset)
    return {"sets": found[:limit], "more": len(found) > limit}

  @app.get("/api/deal-sets/{match}/{set_number}")
  async def deal_set(match: str, set_number: int,
                     x_user_key: Optional[str] = fastapi.Header(None)):
    only_admin(x_user_key)
    return db.set_deals(match, set_number)

  @app.get("/api/deals/{match}/{number}")
  async def deal(match: str, number: int,
                 x_user_key: Optional[str] = fastapi.Header(None)):
    only_admin(x_user_key)
    entry = db.deal(match, number)
    if entry is None:
      raise fastapi.HTTPException(404, "no such deal")
    return entry


def _add_socket(app: fastapi.FastAPI, lobby: lobby_lib.Lobby) -> None:
  """WebSocket /ws/tables/{id}: the table's snapshots, as the seat token
  sees them, or every hand for the admin (?admin=<device key>)."""

  @app.websocket("/ws/tables/{table_id}")
  async def watch(websocket: fastapi.WebSocket, table_id: str):
    try:
      table = lobby.get(table_id)
    except KeyError:
      await websocket.close(code=4404)
      return
    await websocket.accept()
    admin_key = websocket.query_params.get("admin")
    reveal = bool(admin_key) and lobby.db.is_admin(lobby.db.user_of_key(admin_key))
    token = None if reveal else (websocket.query_params.get("token") or None)
    listener = table_lib.Listener(token, websocket.send_json, reveal)
    await table.attach(listener)
    try:
      while True:
        await _received(table, listener, await websocket.receive_text())
    except fastapi.WebSocketDisconnect:
      pass
    finally:
      table.detach(listener)


async def _received(
    table: table_lib.Table, listener: table_lib.Listener, text: str
) -> None:
  """One message from a table's socket: a chat line, else (pings, anything
  unknown) nothing."""
  if not text.startswith("{"):
    return  # "ping"
  try:
    message = json.loads(text)
  except ValueError:
    return
  if not isinstance(message, dict) or message.get("type") != "chat":
    return
  token = None if listener.reveal else listener.token
  try:
    table.chat(token, message.get("text"))
  except table_lib.TableError as e:
    await listener.send({"type": "chatError", "error": str(e)})


# The web app manifest's type, which Python's table may lack.
mimetypes.add_type("application/manifest+json", ".webmanifest")

# Files the browser must check for on every load, not keep: the service
# worker and the app manifest (client/public).
_NO_CACHE = ("sw.js", "manifest.webmanifest")


def _add_client(app: fastapi.FastAPI, settings: config_lib.Settings) -> None:
  """The client: built files, and index.html for its own routes."""
  index = os.path.join(settings.client_dir, "index.html")
  assets = os.path.join(settings.client_dir, "assets")
  if os.path.isdir(assets):
    app.mount("/assets", staticfiles.StaticFiles(directory=assets), "assets")

  @app.get("/{path:path}", include_in_schema=False)
  def client(path: str):
    if path.startswith(("api/", "ws/")):
      raise fastapi.HTTPException(404)
    target = os.path.normpath(os.path.join(settings.client_dir, path))
    if (
        path
        and target.startswith(os.path.normpath(settings.client_dir) + os.sep)
        and os.path.isfile(target)
    ):
      headers = {"Cache-Control": "no-cache"} if path in _NO_CACHE else None
      return responses.FileResponse(target, headers=headers)
    if os.path.isfile(index):
      return responses.FileResponse(index)
    return responses.PlainTextResponse(
        "The client is not built yet (scripts/build_client.sh).", 503
    )


def serve(settings: Optional[config_lib.Settings] = None) -> None:
  """Runs the site on settings.port."""
  import asyncio  # pylint: disable=g-import-not-at-top
  import uvicorn  # pylint: disable=g-import-not-at-top

  settings = settings or config_lib.from_env()
  main = create_app(settings)
  servers = [
      uvicorn.Server(uvicorn.Config(
          main, host=settings.host, port=settings.port, log_level="warning"
      ))
  ]
  print(f"Schnaps: http://{settings.host}:{settings.port}", flush=True)

  async def run():
    await asyncio.gather(*(s.serve() for s in servers))

  asyncio.run(run())


def __getattr__(name: str):
  # `uvicorn schnaps_web.app:app` builds the real app (with the Neural
  # player) on first access, so importing this module stays cheap.
  if name == "app":
    global app  # pylint: disable=global-variable-undefined
    app = create_app()
    return app
  raise AttributeError(name)


if __name__ == "__main__":
  serve()
