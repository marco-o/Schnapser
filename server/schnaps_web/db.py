"""The site's small database: users, pair ratings and a log of past sets.

One SQLite file, schnaps.db, in settings.db_dir (by default data/db/;
empty: an in-memory database, for tests). Tables:

  users        lower (the lower-case username, primary key), name, created,
               salt, hash, iterations
  device_keys  hash (SHA-256 of a device key, primary key), user (users.
               lower), created
  pairs        key (rating.py's pair key), members (JSON list), rating,
               won, lost, last
  sets         one row per finished set (Db.record_set): id, time, match,
               table_name, rated (0/1), and entry, the whole set as JSON:
               when, the table, the match id, the four players, every deal
               of the set, the winner and the rating change. It is the
               history: the pairs can be rebuilt from it (Db.rebuild_ratings).
  deals        the deal log, for looking into the bots' choices: one row
               per finished deal, whether or not its set ends (Db.record_deal;
               the newest MAX_LOGGED_DEALS): id, time, match, table_name,
               contract, and entry, the deal as JSON: the players, the
               hands as dealt, every move (a bot's bids with the value it
               gave each bid it could make, every bid's contract success
               chances), the tricks and the result. Read it with
               `python -m schnaps_web.tools.deals`, or on the deal page
               (/deal/<match>/<number>, the admin's). Flagged deals are
               dropped like the others.
  settings     key (primary key), value (JSON): the site settings the
               admin changes (SETTING_DEFAULTS: show_ratings); may be
               missing from an uploaded older database.

Accounts: a username and a password (PBKDF2-SHA256, salted). Registering
or logging in gives the browser a device key, a long random token; the
server keeps only its SHA-256. With the key a device plays as that user
without the password again, until it logs out.

A finished set's log row and its rating change are written in one
transaction. One server process owns the file. Keep it on a local disk
(not a network share: SQLite needs working file locks).

The admin. The account named ADMIN ("admin") may download the whole
database file and replace it with another (Db.export_file, Db.replace_file;
app.py's /api/admin/database). Nobody can register that name from the site:
the account is made, or its password reset, on the server with
`python -m schnaps_web.tools.set_admin` (Db.set_admin_password). Replacing
the database first copies the current one to backups/ beside it, and keeps
the admin account as it was (its password and its logged-in devices).
The admin can also list the accounts and give one a new random password
(Db.users, Db.reset_password), and watch any table with every hand shown
(app.py's WebSocket with ?admin=<key>).

Before SQLite the database was three JSON files in the same directory
(users.json, ratings.json, sets.jsonl). When schnaps.db does not exist yet
and those files do, they are imported once (Db.import_json) and then left
alone, as a backup.
"""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
import threading
import time
from typing import Any, Optional

from schnaps_web import rating as rating_lib

USERNAME_MAX = 20
PASSWORD_MIN = 4
PASSWORD_MAX = 200
ITERATIONS = 200_000

#: The database file's name in the directory.
FILE = "schnaps.db"

#: The schema's version (PRAGMA user_version).
SCHEMA_VERSION = 1

#: The one account that may download and replace the database.
ADMIN = "admin"
#: Its shortest password (it can replace the whole database).
ADMIN_PASSWORD_MIN = 10

#: The letters of a password the admin hands out (no 0/O, 1/l/I).
RESET_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
#: Its length.
RESET_LENGTH = 10

#: How every SQLite file begins.
SQLITE_HEADER = b"SQLite format 3\x00"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  lower      TEXT PRIMARY KEY,
  name       TEXT NOT NULL,
  created    TEXT NOT NULL,
  salt       TEXT NOT NULL,
  hash       TEXT NOT NULL,
  iterations INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS device_keys (
  hash    TEXT PRIMARY KEY,
  user    TEXT NOT NULL REFERENCES users(lower) ON DELETE CASCADE,
  created TEXT
);
CREATE INDEX IF NOT EXISTS device_keys_user ON device_keys(user);
CREATE TABLE IF NOT EXISTS pairs (
  key     TEXT PRIMARY KEY,
  members TEXT NOT NULL,
  rating  REAL NOT NULL,
  won     INTEGER NOT NULL,
  lost    INTEGER NOT NULL,
  last    TEXT
);
CREATE TABLE IF NOT EXISTS sets (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  time       TEXT NOT NULL,
  match      TEXT,
  table_name TEXT,
  rated      INTEGER NOT NULL,
  entry      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sets_time ON sets(time);
CREATE TABLE IF NOT EXISTS deals (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  time       TEXT NOT NULL,
  match      TEXT,
  table_name TEXT,
  contract   TEXT,
  entry      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS deals_time ON deals(time);
CREATE TABLE IF NOT EXISTS settings (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

#: Tables an uploaded database may lack (older sites had none): they are
#: created empty, so their defaults apply.
OPTIONAL_TABLES = frozenset({"settings", "deals"})

#: The most deals the deal log keeps (Db.record_deal drops the oldest).
MAX_LOGGED_DEALS = 5_000

#: The most deals one listing returns (Db.deal_list).
MAX_LISTED_DEALS = 100

#: SQL: a logged deal nobody flagged (its "flagged" missing or empty).
_NOT_FLAGGED = "coalesce(json_array_length(entry, '$.flagged'), 0) = 0"

#: The site settings the admin changes (Db.settings): name -> default.
SETTING_DEFAULTS = {"show_ratings": True}


def _deal_summary(e: dict) -> dict:
  """A logged deal's line in a list (Db.deal_list, Db.set_deals)."""
  return {
      "match": e.get("match"),
      "number": e.get("number"),
      "set_number": e.get("set_number"),
      "time": e.get("time"),
      "table": e.get("table"),
      "players": [p.get("name") for p in e.get("players") or []],
      **{k: e.get(k) for k in
         ("contract", "declarer", "flecks", "winner", "points", "need_after")},
      "flagged": e.get("flagged") or [],
  }


class AccountError(ValueError):
  """A registration or login the database refuses."""


class DatabaseFileError(ValueError):
  """An uploaded file that is not a usable database of this site."""


def _columns(conn: sqlite3.Connection) -> dict[str, set[str]]:
  """{table: its column names} of a database."""
  tables = [
      r[0] for r in conn.execute(
          "SELECT name FROM sqlite_master WHERE type = 'table'"
      )
  ]
  return {
      t: {r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')}
      for t in tables
  }


def now() -> str:
  """The time in UTC, ISO 8601 to the second."""
  return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _hash_password(password: str, salt: bytes, iterations: int) -> str:
  return hashlib.pbkdf2_hmac(
      "sha256", password.encode(), salt, iterations
  ).hex()


def _hash_key(key: str) -> str:
  return hashlib.sha256(key.encode()).hexdigest()


def _lower(name: str) -> str:
  return " ".join(name.split()).lower()


def clean_username(name: Any) -> str:
  """A trimmed username: not empty, at most USERNAME_MAX characters, no "+"."""
  if not isinstance(name, str) or not name.strip():
    raise AccountError("a username is required")
  name = " ".join(name.split())
  if len(name) > USERNAME_MAX:
    raise AccountError(
        f"the username is longer than {USERNAME_MAX} characters"
    )
  if "+" in name:
    raise AccountError("a username may not contain +")
  return name


class Db:
  """The database (module doc).

  Args:
    directory: where schnaps.db lives; None or "": in memory only.
  """

  def __init__(self, directory: Optional[str] = None):
    self._dir = directory or None
    # The site calls the database from the event loop; the lock keeps it
    # safe should a call ever come from a worker thread.
    self._lock = threading.RLock()
    if self._dir:
      os.makedirs(self._dir, exist_ok=True)
      path = os.path.join(self._dir, FILE)
      fresh = not os.path.exists(path)
    else:
      path, fresh = ":memory:", False
    self._conn = sqlite3.connect(path, check_same_thread=False)
    self._conn.row_factory = sqlite3.Row
    self._conn.execute("PRAGMA foreign_keys = ON")
    self._conn.executescript(_SCHEMA)
    self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    self._conn.commit()
    if fresh and self._has_json(self._dir):
      counts = self.import_json(self._dir)
      print(
          f"Database: imported {counts['users']} users, {counts['pairs']} "
          f"pairs and {counts['sets']} sets from the JSON files into "
          f"{path} (the JSON files are kept, but no longer used).",
          flush=True,
      )

  def close(self) -> None:
    """Closes the file (the object is unusable afterwards)."""
    with self._lock:
      self._conn.close()

  # -- the JSON files from before SQLite -------------------------------------

  @staticmethod
  def _has_json(directory: str) -> bool:
    return any(
        os.path.exists(os.path.join(directory, n))
        for n in ("users.json", "ratings.json", "sets.jsonl")
    )

  def import_json(self, directory: str) -> dict:
    """Imports users.json, ratings.json and sets.jsonl from `directory`.

    Missing files are skipped. Runs in one transaction; the pairs are taken
    as stored (not rebuilt from the log).

    Returns:
      {"users", "pairs", "sets"}: how many of each were imported.
    """

    def load(name: str) -> dict:
      try:
        with open(os.path.join(directory, name), encoding="utf-8") as f:
          return json.load(f)
      except FileNotFoundError:
        return {}

    users = load("users.json").get("users", {})
    pairs = load("ratings.json").get("pairs", {})
    try:
      with open(os.path.join(directory, "sets.jsonl"), encoding="utf-8") as f:
        entries = [json.loads(line) for line in f if line.strip()]
    except FileNotFoundError:
      entries = []
    with self._lock, self._conn:
      for lower, u in users.items():
        self._conn.execute(
            "INSERT INTO users (lower, name, created, salt, hash, iterations)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (lower, u["name"], u["created"], u["salt"], u["hash"],
             u["iterations"]),
        )
        self._conn.executemany(
            "INSERT OR IGNORE INTO device_keys (hash, user, created)"
            " VALUES (?, ?, NULL)",
            [(h, lower) for h in u.get("keys", [])],
        )
      for key, p in pairs.items():
        self._put_pair(key, p)
      for entry in entries:
        self._insert_set(entry)
    return {"users": len(users), "pairs": len(pairs), "sets": len(entries)}

  # -- users -----------------------------------------------------------------

  def _user(self, lower: str) -> Optional[sqlite3.Row]:
    return self._conn.execute(
        "SELECT * FROM users WHERE lower = ?", (lower,)
    ).fetchone()

  def register(self, username: Any, password: Any) -> tuple[str, str]:
    """A new account; returns (username, device key)."""
    name = clean_username(username)
    if _lower(name) == ADMIN:
      raise AccountError("that username is taken")
    if self.is_registered(name):
      raise AccountError("that username is taken")
    if not isinstance(password, str) or len(password) < PASSWORD_MIN:
      raise AccountError(
          f"the password needs at least {PASSWORD_MIN} characters"
      )
    if len(password) > PASSWORD_MAX:
      raise AccountError("the password is too long")
    salt = secrets.token_bytes(16)
    hashed = _hash_password(password, salt, ITERATIONS)
    with self._lock:
      try:
        with self._conn:
          self._conn.execute(
              "INSERT INTO users (lower, name, created, salt, hash,"
              " iterations) VALUES (?, ?, ?, ?, ?, ?)",
              (name.lower(), name, now(), salt.hex(), hashed, ITERATIONS),
          )
      except sqlite3.IntegrityError:
        raise AccountError("that username is taken") from None
      return name, self._new_key(name.lower())

  def login(self, username: Any, password: Any) -> tuple[str, str]:
    """Checks the password; returns (username, a new device key)."""
    with self._lock:
      user = self._user(_lower(username)) if isinstance(username, str) else None
    if user is None or not isinstance(password, str) or not hmac.compare_digest(
        user["hash"],
        _hash_password(password, bytes.fromhex(user["salt"]), user["iterations"]),
    ):
      raise AccountError("wrong username or password")
    with self._lock:
      return user["name"], self._new_key(user["lower"])

  def set_admin_password(self, password: Any) -> bool:
    """Makes the ADMIN account with `password`, or resets its password to
    it, forgetting its logged-in devices, when it differs.

    Returns:
      True when the account was made, False when it already existed.
    """
    if not isinstance(password, str) or not (
        ADMIN_PASSWORD_MIN <= len(password) <= PASSWORD_MAX
    ):
      raise AccountError(
          f"the admin password needs {ADMIN_PASSWORD_MIN} to {PASSWORD_MAX}"
          " characters"
      )
    with self._lock:
      user = self._user(ADMIN)
      if user is not None and hmac.compare_digest(
          user["hash"],
          _hash_password(password, bytes.fromhex(user["salt"]), user["iterations"]),
      ):
        return False
      salt = secrets.token_bytes(16)
      hashed = _hash_password(password, salt, ITERATIONS)
      with self._conn:
        if user is None:
          self._conn.execute(
              "INSERT INTO users (lower, name, created, salt, hash,"
              " iterations) VALUES (?, ?, ?, ?, ?, ?)",
              (ADMIN, ADMIN, now(), salt.hex(), hashed, ITERATIONS),
          )
        else:
          self._conn.execute(
              "UPDATE users SET salt = ?, hash = ?, iterations = ?"
              " WHERE lower = ?",
              (salt.hex(), hashed, ITERATIONS, ADMIN),
          )
          self._conn.execute("DELETE FROM device_keys WHERE user = ?", (ADMIN,))
      return user is None

  def users(self) -> list[dict]:
    """Every account, by name: [{"username", "created"}]."""
    with self._lock:
      rows = self._conn.execute(
          "SELECT name, created FROM users ORDER BY lower"
      ).fetchall()
    return [{"username": r["name"], "created": r["created"]} for r in rows]

  def reset_password(self, username: Any) -> tuple[str, str]:
    """Gives an account a new random password and logs its devices out.

    Not for the admin account (tools/set_admin.py sets that one).

    Returns:
      (username, the new password), for the admin to pass on.
    """
    if not isinstance(username, str):
      raise AccountError("no such user")
    lower = _lower(username)
    if lower == ADMIN:
      raise AccountError("the admin password is set with set_admin")
    with self._lock:
      user = self._user(lower)
    if user is None:
      raise AccountError("no such user")
    password = "".join(
        secrets.choice(RESET_ALPHABET) for _ in range(RESET_LENGTH)
    )
    salt = secrets.token_bytes(16)
    hashed = _hash_password(password, salt, ITERATIONS)
    with self._lock, self._conn:
      self._conn.execute(
          "UPDATE users SET salt = ?, hash = ?, iterations = ? WHERE lower = ?",
          (salt.hex(), hashed, ITERATIONS, lower),
      )
      self._conn.execute("DELETE FROM device_keys WHERE user = ?", (lower,))
    return user["name"], password

  @staticmethod
  def is_admin(username: Optional[str]) -> bool:
    """Whether `username` is the admin account."""
    return isinstance(username, str) and _lower(username) == ADMIN

  # -- the whole file (admin) ------------------------------------------------

  def export_file(self) -> bytes:
    """A consistent copy of the whole database, as SQLite file bytes
    (SQLite's online backup, so sets being written meanwhile are either in
    it or not, never half)."""
    with tempfile.TemporaryDirectory() as tmp:
      path = os.path.join(tmp, FILE)
      dst = sqlite3.connect(path)
      try:
        with self._lock:
          self._conn.backup(dst)
      finally:
        dst.close()
      with open(path, "rb") as f:
        return f.read()

  def replace_file(self, data: bytes) -> dict:
    """Replaces the whole database with the SQLite file `data`.

    The file must be a sound SQLite database with this site's tables and
    columns and a schema version no newer than SCHEMA_VERSION; otherwise
    DatabaseFileError and nothing changes. The current database is first
    copied to backups/schnaps-<UTC time>.db beside it (on disk only). The
    admin account stays as it was before (password and devices), whatever
    the file holds, so an upload never locks the admin out; with no admin
    before, the file's own admin account (if any) is kept.

    Returns:
      {"users", "pairs", "sets"}: how many the new database holds, and
      "backup": the copy's path ("" in memory).
    """
    if not data.startswith(SQLITE_HEADER):
      raise DatabaseFileError("not an SQLite database file")
    with tempfile.TemporaryDirectory() as tmp:
      path = os.path.join(tmp, "upload.db")
      with open(path, "wb") as f:
        f.write(data)
      src = sqlite3.connect(path)
      try:
        try:
          ok = src.execute("PRAGMA integrity_check").fetchone()[0]
          version = src.execute("PRAGMA user_version").fetchone()[0]
          have = _columns(src)
        except sqlite3.DatabaseError as e:
          raise DatabaseFileError(f"not a usable database: {e}") from None
        if ok != "ok":
          raise DatabaseFileError(f"the database is damaged: {ok}")
        if version > SCHEMA_VERSION:
          raise DatabaseFileError(
              f"the database is from a newer site (schema {version}, this "
              f"site knows {SCHEMA_VERSION})"
          )
        ref = sqlite3.connect(":memory:")
        ref.executescript(_SCHEMA)
        want = _columns(ref)
        ref.close()
        for table, cols in want.items():
          if table.startswith("sqlite_") or (
              table in OPTIONAL_TABLES and table not in have):
            continue
          missing = cols - have.get(table, set())
          if missing:
            raise DatabaseFileError(
                f"table {table} is missing or lacks {sorted(missing)}"
            )
        backup = ""
        with self._lock:
          if self._dir:
            folder = os.path.join(self._dir, "backups")
            os.makedirs(folder, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
            backup = os.path.join(folder, f"schnaps-{stamp}.db")
            keep = sqlite3.connect(backup)
            try:
              self._conn.backup(keep)
            finally:
              keep.close()
          admin = self._user(ADMIN)
          admin_keys = self._conn.execute(
              "SELECT hash, created FROM device_keys WHERE user = ?", (ADMIN,)
          ).fetchall()
          src.backup(self._conn)
          self._conn.execute("PRAGMA foreign_keys = ON")
          self._conn.executescript(_SCHEMA)
          self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
          self._conn.commit()
          if admin is not None:
            with self._conn:
              self._conn.execute("DELETE FROM device_keys WHERE user = ?", (ADMIN,))
              self._conn.execute(
                  "INSERT OR REPLACE INTO users (lower, name, created, salt,"
                  " hash, iterations) VALUES (?, ?, ?, ?, ?, ?)",
                  tuple(admin[c] for c in
                        ("lower", "name", "created", "salt", "hash", "iterations")),
              )
              self._conn.executemany(
                  "INSERT OR REPLACE INTO device_keys (hash, user, created)"
                  " VALUES (?, ?, ?)",
                  [(k["hash"], ADMIN, k["created"]) for k in admin_keys],
              )
          counts = {
              t: self._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("users", "pairs", "sets")
          }
      finally:
        src.close()
    return {**counts, "backup": backup}

  # -- the deal log ------------------------------------------------------------

  def record_deal(self, entry: dict) -> None:
    """Adds a finished deal to the deal log (module doc), stamped with the
    time, and drops the oldest beyond MAX_LOGGED_DEALS."""
    entry = {"time": now(), **entry}
    with self._lock, self._conn:
      self._conn.execute(
          "INSERT INTO deals (time, match, table_name, contract, entry)"
          " VALUES (?, ?, ?, ?, ?)",
          (entry["time"], entry.get("match"), entry.get("table"),
           entry.get("contract"), json.dumps(entry)),
      )
      self._conn.execute(
          "DELETE FROM deals WHERE id <= (SELECT MAX(id) FROM deals) - ?",
          (MAX_LOGGED_DEALS,),
      )

  def deal(self, match: str, number: int) -> Optional[dict]:
    """The logged deal `number` (from 1) of the match `match`, or None."""
    with self._lock:
      row = self._conn.execute(
          "SELECT entry FROM deals WHERE match = ?"
          " AND json_extract(entry, '$.number') = ? ORDER BY id DESC LIMIT 1",
          (match, number),
      ).fetchone()
    return json.loads(row["entry"]) if row else None

  def flag_deal(self, match: str, number: int, flagged: list) -> bool:
    """Sets the seats that flagged a logged deal; False if it is not there."""
    with self._lock, self._conn:
      cur = self._conn.execute(
          "UPDATE deals SET entry = json_set(entry, '$.flagged', json(?))"
          " WHERE match = ? AND json_extract(entry, '$.number') = ?",
          (json.dumps(flagged), match, number),
      )
    return cur.rowcount > 0

  def deal_list(self, limit: int = 50, flagged: bool = False,
                player: Optional[str] = None, offset: int = 0) -> list[dict]:
    """The newest logged deals first, at most `limit` (1..MAX_LISTED_DEALS)
    after skipping `offset`, as summaries: {"match", "number", "set_number", "time", "table",
    "players" (names by seat), "contract", "declarer", "flecks", "winner",
    "points", "flagged"}. `flagged`: only flagged ones; `player`: only
    those with a seat of that name (any case)."""
    limit = max(1, min(int(limit), MAX_LISTED_DEALS))
    offset = max(0, int(offset))
    where, args = [], []
    if flagged:
      where.append("NOT " + _NOT_FLAGGED)
    if player:
      where.append(
          "EXISTS (SELECT 1 FROM json_each(entry, '$.players') p"
          " WHERE lower(json_extract(p.value, '$.name')) = lower(?))")
      args.append(player.strip())
    sql = "SELECT entry FROM deals"
    if where:
      sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    with self._lock:
      rows = self._conn.execute(sql, (*args, limit, offset)).fetchall()
    return [_deal_summary(json.loads(r["entry"])) for r in rows]

  def set_list(self, limit: int = 50, flagged: bool = False,
               offset: int = 0) -> list[dict]:
    """The logged deals grouped by set (match and set number), the set
    with the newest deal first, at most `limit` (1..MAX_LISTED_DEALS) after
    skipping `offset`: {"match", "set_number", "table", "first" and "last"
    (the times of its first and last logged deal), "deals" (how many are
    logged; the oldest set may have lost some to the log's limit),
    "players" (names by seat, at its last deal), "need" (each pair's points
    still needed after its last deal), "winner" (the pair that won it, or
    None while unfinished), "flagged" (how many of its deals are flagged)}.
    `flagged`: only sets with a flagged deal."""
    limit = max(1, min(int(limit), MAX_LISTED_DEALS))
    offset = max(0, int(offset))
    sql = (
        "SELECT match, json_extract(entry, '$.set_number') AS set_number,"
        " MAX(id) AS last_id, MIN(time) AS first, MAX(time) AS last,"
        " COUNT(*) AS deals,"
        " SUM(NOT " + _NOT_FLAGGED + ") AS flagged"
        " FROM deals GROUP BY match, set_number")
    if flagged:
      sql += " HAVING flagged > 0"
    sql += " ORDER BY last_id DESC LIMIT ? OFFSET ?"
    with self._lock:
      groups = self._conn.execute(sql, (limit, offset)).fetchall()
      lasts = {
          r["id"]: json.loads(r["entry"]) for r in self._conn.execute(
              "SELECT id, entry FROM deals WHERE id IN (%s)"
              % ",".join("?" * len(groups)), [g["last_id"] for g in groups])
      } if groups else {}
    out = []
    for g in groups:
      e = lasts.get(g["last_id"], {})
      need = e.get("need_after") or [None, None]
      winner = next((p for p in (0, 1)
                     if need[p] is not None and need[p] <= 0), None)
      out.append({
          "match": g["match"],
          "set_number": g["set_number"],
          "table": e.get("table"),
          "first": g["first"],
          "last": g["last"],
          "deals": g["deals"],
          "players": [p.get("name") for p in e.get("players") or []],
          "need": need,
          "winner": winner,
          "flagged": g["flagged"],
      })
    return out

  def set_deals(self, match: str, set_number: int) -> list[dict]:
    """Every logged deal of a set, in play order, as deal_list summaries."""
    with self._lock:
      rows = self._conn.execute(
          "SELECT entry FROM deals WHERE match = ?"
          " AND json_extract(entry, '$.set_number') = ? ORDER BY id",
          (match, set_number)).fetchall()
    return [_deal_summary(json.loads(r["entry"])) for r in rows]

  def deals(self, limit: int = 20, contract: Optional[str] = None,
            table: Optional[str] = None) -> list[dict]:
    """The newest logged deals, oldest first: at most `limit`, only of
    `contract` and of tables named `table` (any case) when given."""
    where, args = [], []
    if contract:
      where.append("lower(contract) = lower(?)")
      args.append(contract)
    if table:
      where.append("lower(table_name) = lower(?)")
      args.append(table)
    sql = "SELECT entry FROM deals"
    if where:
      sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    with self._lock:
      rows = self._conn.execute(sql, (*args, limit)).fetchall()
    return [json.loads(r["entry"]) for r in reversed(rows)]

  # -- site settings ----------------------------------------------------------

  def settings(self) -> dict:
    """{name: value} of every site setting (SETTING_DEFAULTS where unset)."""
    with self._lock:
      rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
    stored = {r["key"]: json.loads(r["value"]) for r in rows}
    return {k: stored.get(k, d) for k, d in SETTING_DEFAULTS.items()}

  def set_setting(self, name: str, value: Any) -> None:
    """Stores a site setting; KeyError for an unknown name, TypeError for a
    value whose type differs from the default's."""
    default = SETTING_DEFAULTS[name]
    if type(value) is not type(default):
      raise TypeError(f"{name} takes a {type(default).__name__}")
    with self._lock, self._conn:
      self._conn.execute(
          "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
          (name, json.dumps(value)),
      )

  @property
  def show_ratings(self) -> bool:
    """Whether players see ratings (the admin's switch; they are kept and
    updated either way)."""
    return self.settings()["show_ratings"]

  def _new_key(self, lower: str) -> str:
    key = secrets.token_urlsafe(24)
    with self._lock, self._conn:
      self._conn.execute(
          "INSERT INTO device_keys (hash, user, created) VALUES (?, ?, ?)",
          (_hash_key(key), lower, now()),
      )
    return key

  def user_of_key(self, key: Optional[str]) -> Optional[str]:
    """The username a device key belongs to, or None."""
    if not key:
      return None
    with self._lock:
      row = self._conn.execute(
          "SELECT users.name FROM device_keys JOIN users"
          " ON users.lower = device_keys.user WHERE device_keys.hash = ?",
          (_hash_key(key),),
      ).fetchone()
    return row["name"] if row else None

  def logout(self, key: Optional[str]) -> None:
    """Forgets a device key (the device then needs the password again)."""
    if not key:
      return
    with self._lock, self._conn:
      self._conn.execute(
          "DELETE FROM device_keys WHERE hash = ?", (_hash_key(key),)
      )

  def is_registered(self, name: str) -> bool:
    """Whether `name` (any case) is someone's username."""
    with self._lock:
      return self._user(_lower(name)) is not None

  def _names(self) -> dict[str, str]:
    """Every user's lower-case username -> username."""
    return {
        r["lower"]: r["name"]
        for r in self._conn.execute("SELECT lower, name FROM users")
    }

  def name_of(self, identity: str) -> str:
    """What a rating identity shows: the username, or the bot's label."""
    with self._lock:
      return self._name_of(identity, None)

  def _name_of(self, identity: str, names: Optional[dict]) -> str:
    if identity.startswith(rating_lib.USER):
      lower = identity[len(rating_lib.USER):]
      if names is None:
        user = self._user(lower)
        return user["name"] if user else lower
      return names.get(lower, lower)
    return rating_lib.bot_label(identity[len(rating_lib.BOT):])

  # -- ratings ---------------------------------------------------------------

  def _pair(self, key: str) -> Optional[sqlite3.Row]:
    return self._conn.execute(
        "SELECT * FROM pairs WHERE key = ?", (key,)
    ).fetchone()

  def _put_pair(self, key: str, p: dict) -> None:
    self._conn.execute(
        "INSERT OR REPLACE INTO pairs (key, members, rating, won, lost, last)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (key, json.dumps(p["members"]), p["rating"], p["won"], p["lost"],
         p["last"]),
    )

  def rating(self, key: str) -> float:
    """A pair's rating (rating.START while it has played no rated set)."""
    with self._lock:
      pair = self._pair(key)
    return pair["rating"] if pair else rating_lib.START

  def record_set(self, entry: dict) -> dict:
    """Logs a finished set and, when it is rated, updates both pairs.

    Args:
      entry: the set (module doc, sets), with "pairs" (the keys of pair 0
        and pair 1, or None when the set is not rated) and "winner" (0 or
        1).

    Returns:
      The logged entry, with "time" and "ratings": {"before": [r0, r1],
      "after": [r0, r1]} (None when not rated).
    """
    entry = dict(entry, time=entry.get("time") or now(), ratings=None)
    with self._lock, self._conn:
      if entry.get("pairs"):
        entry["ratings"] = self._apply(
            entry["pairs"], entry["winner"], entry["time"]
        )
      self._insert_set(entry)
    return entry

  def _apply(self, pairs, winner: int, when: str) -> dict:
    """Updates both pairs' rows (inside the caller's transaction)."""
    before = [self.rating(k) for k in pairs]
    w, l = rating_lib.update(before[winner], before[1 - winner])
    after = [0.0, 0.0]
    after[winner], after[1 - winner] = w, l
    for i, key in enumerate(pairs):
      row = self._pair(key)
      pair = (
          {"members": json.loads(row["members"]), "won": row["won"],
           "lost": row["lost"]}
          if row else
          {"members": rating_lib.members(key), "won": 0, "lost": 0}
      )
      pair["rating"] = after[i]
      pair["won" if i == winner else "lost"] += 1
      pair["last"] = when
      self._put_pair(key, pair)
    return {"before": before, "after": after}

  def _insert_set(self, entry: dict) -> None:
    self._conn.execute(
        "INSERT INTO sets (time, match, table_name, rated, entry)"
        " VALUES (?, ?, ?, ?, ?)",
        (entry.get("time") or now(), entry.get("match"), entry.get("table"),
         1 if entry.get("ratings") else 0,
         json.dumps(entry, ensure_ascii=False, sort_keys=True)),
    )

  def sets(self) -> list[dict]:
    """Every logged set, oldest first."""
    with self._lock:
      rows = self._conn.execute("SELECT entry FROM sets ORDER BY id").fetchall()
    return [json.loads(r["entry"]) for r in rows]

  def rebuild_ratings(self) -> None:
    """Recomputes every pair's rating from the log (the sets table)."""
    entries = self.sets()
    with self._lock, self._conn:
      self._conn.execute("DELETE FROM pairs")
      for entry in entries:
        if entry.get("pairs"):
          self._apply(entry["pairs"], entry["winner"], entry["time"])

  def standings(self) -> list[dict]:
    """Every rated pair, best first: {"key", "players": [{"name", "bot"}],
    "rating" (rounded), "won", "lost", "last"}."""
    with self._lock:
      names = self._names()
      rows = self._conn.execute("SELECT * FROM pairs").fetchall()
    out = []
    for row in rows:
      out.append({
          "key": row["key"],
          "players": [
              {"name": self._name_of(m, names),
               "bot": m.startswith(rating_lib.BOT)}
              for m in json.loads(row["members"])
          ],
          "rating": round(row["rating"]),
          "won": row["won"],
          "lost": row["lost"],
          "last": row["last"],
      })
    out.sort(key=lambda p: (-p["rating"], -(p["won"] + p["lost"]), p["key"]))
    return out
