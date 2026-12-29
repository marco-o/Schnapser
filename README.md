# Schnaps web site

A small site for playing Bauernschnapsen on the home network. Open it,
say who you are (an account, or a guest nickname), and then:

- **start a table**, or **take a free seat** at someone else's (also during
  a running match), or **watch** any table;
- if you created the table, **fill seats** with the Bologna, Firenze, Verona or Napoli bot,
  remove bots, and **start the match** once all four seats are filled;
- see the **ratings** of every pair in the lobby;
- **chat** at the table: the box under the green table shows the lines
  ("Name: text", emoji welcome), and a seated player types into it and
  presses Enter to send. Spectators read along but cannot write. Lines are
  at most 200 characters, a seat may send 5 in any 10 seconds, and someone
  who joins later sees the last 50. Bots ignore the chat. The 🎤 button
  records a **voice message** of up to 30 seconds (press it again, or
  **Send**, to send; ✕ throws it away). It plays for the others as it
  arrives and stays in the chat as a button with the sender's name that
  plays it again. The browser records it itself (Opus, or AAC on older
  Safari); browsers allow the microphone only over HTTPS or on
  `localhost`, so on `http://<lan address>:8000` the button is disabled.

**Accounts and ratings:**

- **Register** in the lobby with a username and a password (**Log in or
  register**). The device then remembers the account: next time the lobby
  only asks **Who's playing?** with one button per account on that device
  (no password). A shared tablet can remember several accounts; **Log out**
  forgets one on that device.
- **Guests** still play with just a nickname, unrated. A guest can't use a
  registered username.
- **Pairs are rated, not players** (Elo). A pair is two players, whatever
  their seats; bots count by their kind ("Anna & Bologna bot", "Verona bot
  & Verona bot"), never by the first names they get at a table, so all
  Verona + Verona pairs are one pair. Every pair starts at **600**.
- **Each set changes the ratings.** The winners gain and the losers drop
  32 × (1 − E), where E = 1 / (1 + 10^((loser − winner) / 400)) is the
  winners' expected score: 16 points between equal pairs, more for an
  upset.
- **A set counts only if** every seat had the same logged-in user or bot
  for the whole set, and the two pairs differ (Verona + Verona against
  Verona + Verona doesn't count). Tables with only bots count too.
- **Where you see it:** the lobby's **Ratings** list (best first, won–lost
  sets, "Only my pairs"), each table's pair ratings in the lobby and on the
  scoreboard, and the change ("600 → 616 (+16)") or why a set wasn't rated
  in the result when a set ends. The admin can hide all of this from the
  players (sets are still rated meanwhile; `docs/admin.md`).
- **The database** is one SQLite file, `data/db/schnaps.db` (not in git),
  with six tables: `settings` (the admin's switches), `deals` (the deal
  log: every deal's hands, moves, tricks, the bots' bid values and the
  bid chances, for looking into their choices; any seated
  player can flag a deal with ⚑ at the table; only the admin sees each
  deal's page, `/deal/<match>/<number>`, and the lobby's Deal log;
  `docs/admin.md`), `users` (usernames, salted PBKDF2 password hashes),
  `device_keys` (hashes of the device keys), `pairs` (each pair's rating
  and won–lost) and `sets`, one row per finished set: the table, the match,
  the four players, every deal of the set, the winner and the rating
  change, as JSON. A set's row and its rating change are written in one
  transaction. The ratings can be rebuilt from the sets (`Db.rebuild_ratings`
  in `server/schnaps_web/db.py`). Keep the file on a local disk, not a
  network share.
- **From the JSON files:** the database used to be `users.json`,
  `ratings.json` and `sets.jsonl` in the same folder. On the first start
  without `schnaps.db` they are imported once (accounts, device keys,
  ratings and the set log, so nobody has to log in again); afterwards
  they are left alone as a backup.
- **The admin** is the account named `admin`, the only one that may
  download the whole database and load another in its place (two buttons
  under its name in the lobby; `GET` / `PUT /api/admin/database`). Nobody
  can register that name from the site. The account is made, or its
  password reset, with a command on the machine that runs the site (see
  "Setting the admin password" below). A loaded file must be a database of
  this site (the same tables, a schema no newer, not damaged); the
  database it replaces is first copied to `backups/schnaps-<UTC time>.db`
  beside it, and the admin account stays as it was (password and logged-in
  devices), so a loaded file can't lock the admin out.

**How a match runs:**

- **Seats:** seats 1 and 3 are partners, so are seats 2 and 4. Players and
  pairs are shown by name only (no compass points).
- **Sets:** both pairs start at **31** and
  count down by the points they win. The first pair at or below 0 wins the
  set.
- **Match:** best of **3 sets**. Then the creator can start a new match.
- **Dealer:** moves one seat clockwise after every deal. The **Caller**
  (chooses trump, bids first) is the dealer's left neighbour.
- **Deal points:**
  - Normal game: 1, 2 or 3.
  - Contracts: Schnapser 6, Lomt 9, Bauern 12, Jodler 18, Hermort 24.
  - Each fleck doubles the points.
  - A failed contract scores for the opponents.
- **Contracts end as soon as they are decided:**
  - **Schnapser:** the declarer's pair must win each of the first three
    tricks and reach 66 by then. The deal stops at the first trick the
    defenders win.
  - **Lomt and Bauern:** the deal stops at the first trick the declarer
    doesn't win.
- **On the green table, next to each name:** the trump's suit sign next to
  the Caller, then the player's bids in order (Pass, Fleck, Schnapser, …).
- **Bid buttons** name the game only ("Schnapser", "Lomt"). A call whose
  chance of success is above 20% shows it, e.g. "Schnapser 43%". The
  chances come from a pre-computed table (`server/schnaps_web/game/
  success_table.json`): per hand class and seat, the success chance the
  contract network's value head predicted in the round-2 measurements
  (Docker/forced-contract-option.md). Rebuild it with
  `python3 scripts/build_success_table.py ~/schnaps_forced_measure_lomt.json
  ~/schnaps_forced_measure_bauern.json ~/schnaps_forced_measure_schnapser_r2.json`.
- **Fleck in a Normal game** shows your pair's chance of winning it when
  that is 55% or more, e.g. "Fleck 62%". It is the bots' own estimate
  (Bologna's, or Firenze's, Napoli's or Verona's when Bologna is not
  offered) for your hand, worked out once when your turn comes. Not on a
  fleck back: after the other pair flecked the estimate is far too
  hopeful (`scripts/fleck_calibration.py`).
  Jodler and Hermort have no table (they win at once).
- **Bots** get a random Harry Potter first name, a different one per seat;
  the seat list says which bot it is ("Hermione (Firenze bot)").
- **20 and 40:** a declaration shows on the green table over the trick it
  leads ("Anna: 40 ♥ Herz"), and next to the player's name for the rest of
  the deal.
- **Cards taken:** once your pair has won a trick, a small face-down pile
  lies beside your hand (beside your partner's on a narrow screen) with the
  number of cards in it. Press it to see your pair's tricks in a window over
  the table; ✕, Escape or a press beside the window closes it. The server
  sends each player only their own pair's tricks, and spectators none.
- **Tables opened with "Open table +"** (a sort of pro mode, marked
  "Table +") don't show the card points and tricks of the deal, nor the
  number on the taken pile, while it is played: the players add them up
  themselves. They show once the deal is over, until the next one starts;
  the server sends them to nobody before that. The set's points to go and
  the result of each deal show as usual.
- **Three bots: Bologna, Firenze and Verona** (in the code and the docs:
  Basic, Large and 2a). Bologna and Firenze share the bidder and the
  Schnapser, Lomt and Bauern networks. They differ in the Normal-game
  network: Bologna has the compact one trained on the laptop, Firenze the
  bigger one trained on a rented GPU (Docker/gpu-training.md, step 4).
  Verona has the same bidder, but ONE network, trained on a GPU on every
  contract at once, plays the cards in every game (step 2a,
  Docker/step2a-options.md). Over full deals Verona beat Firenze by +0.20
  ± 0.05 points per deal.
- **Napoli searches instead of using a network for the cards.** At each
  card it deals the cards it can't see 50 times, in ways that fit what it
  knows (hand sizes, a declared pair's other card, who showed out of a
  suit, who didn't beat or overtrump when they had to), solves each deal
  exactly with all cards open, and plays the card with the best average
  (game/search.py). It never looks at another hand. The trump choice and
  the bidding are Bologna's. Its weakness: it plays as if everyone,
  partner included, will know every hand after this card. It hasn't been
  measured against the other bots yet.
- **When a deal ends early** (a Jodler or Hermort lost, a Schnapser that
  missed a trick, a resignation) everyone sees the cards still in hand.
- **Both bots bid with the set in mind.** It values a bid only by
  the points that still count for the set. It flecks only when the fleck
  can't cost the set (the other side needs no more points than the contract
  is worth, e.g. 9 or less against a Lomt), or when it's at least 75% sure.
- **Never a Lomt without an As** (nor a Bauern without the trump As):
  whatever the declarer leads, whoever holds that suit's As must beat it,
  so the first trick is lost.
- **An "aufgelegt" (sure) Lomt or Bauern counts as 100%**, for the bots and
  on the bid button, whatever the tables say. In every suit held the hand
  has the As and either nothing missing above its lowest card, or the Zehn
  too (AZ plus any smaller cards), or 4 cards. A Bauern also needs at
  least 3 trumps, and the Caller must be the declarer or its partner: the
  Caller leads the first trick, and when it is an opponent an early ruff can
  beat such a hand, so there the tables still count.
- **Never a fleck against a Lomt or a Bauern**, unless it can't cost the
  set (the declarer's pair needs 9 or less against a Lomt, 12 or less
  against a Bauern). Against a Bauern a bot also flecks with 3 trumps, or
  2 trumps one of which is the trump Zehn (the declarer holds the trump As;
  once it falls the Zehn takes a trick). The declarer's pair flecking back
  keeps the rule above.
- **A fleck in a Normal game** needs an expected 1.5 points per single
  deal. **Flecking back** after the other pair's fleck is judged with a
  corrected estimate: their fleck says their hands are good, which the bot's
  own estimate can't know. The correction comes from deals the bots played
  (`scripts/fleck_calibration.py`): when the other pair had flecked, the
  bots lost far more than their estimates said.
- **Between deals:** the result shows for 5 seconds, then the next deal
  starts.
- **Disconnects:** the table waits for the player to come back. Reloading
  the page, or reopening it in the same browser, returns you to your seat.

Your seat is protected by a private token kept in your browser (an
account only decides which name you sit down with). Nobody, including
spectators, can see another player's cards, except the admin.

**The admin closes tables.** Logged in as `admin`, each table in the
lobby has a **Close table** button: it closes the table for everyone at it
(a table its players left open, say).

**The admin's all-cards view.** Logged in as `admin`, each table in the
lobby has an **All cards** button: it opens the table read-only
(`/watch/<id>`), with **every hand face up** and nothing to change (no
seats, no moves). The server checks the admin's device key on the
WebSocket (`?admin=<key>`); anyone else opening `/watch/<id>` gets the
plain spectator view. The admin who also plays can peek this way, so the
admin account is best kept by someone trusted. (This replaces the old
all-cards watch port, 8001, which is gone.)

## Running it

Everything runs in the WSL distro **Ubuntu**, from PowerShell.

1. **One-time setup:** Node 22 for the client build, plus FastAPI and
   uvicorn in the open_spiel venv.

   ```powershell
   wsl -d Ubuntu -- bash /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/install.sh
   ```

2. **Build the client.** Repeat this after changing anything in `client/`.

   ```powershell
   wsl -d Ubuntu -- bash /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/build_client.sh
   ```

3. **Start the site.** It takes about a minute while the three
   players load and compile. Then open <http://localhost:8000>. Ctrl-C
   stops it.

   ```powershell
   wsl -d Ubuntu -- bash /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/start_site.sh
   ```

   Accounts and ratings are kept in `data/db/` (created on first use) and
   survive restarts. `SCHNAPS_WEB_DB_DIR=<dir>` keeps them elsewhere; an
   empty value keeps them in memory only. To start the ratings over, stop
   the site and empty the two tables (accounts stay):

   ```powershell
   wsl -d Ubuntu -- python3 -c "import sqlite3; c = sqlite3.connect('/mnt/c/Users/marco/Documents/git/Docker/schnaps-web/data/db/schnaps.db'); c.executescript('DELETE FROM pairs; DELETE FROM sets;')"
   ```

   Deleting `schnaps.db` removes the accounts too. If the old JSON files
   are still next to it, the next start imports them again, so move them
   away first.

   To back the database up while the site runs, use SQLite's own copy
   (a plain file copy can catch a write half done):

   ```powershell
   wsl -d Ubuntu -- python3 -c "import sqlite3; sqlite3.connect('/mnt/c/Users/marco/Documents/git/Docker/schnaps-web/data/db/schnaps.db').backup(sqlite3.connect('/mnt/c/Users/marco/Documents/schnaps-backup.db'))"
   ```

The Basic player is in `models/basic_player`. To rebuild it from the
trained networks in `~`, run `scripts/build_model.sh --overwrite`. It uses:

- `~/schnaps_normal@4000` for the Normal game;
- `~/schnaps_forced_lomt@1000` and `~/schnaps_forced_bauern@1000`;
- `~/schnaps_forced_schnapser_r2@500` for Schnapser. This network was
  retrained after the rule change (the deal ends at the defenders' first
  trick), so its win estimate, which drives the bid, matches the new rule.

`--part <name>=<checkpoint>` swaps one part's network.

The Large player is in `models/large_player`: `scripts/build_large.sh
--overwrite` builds it with the same parts except the Normal network,
`~/schnaps_normal_big_gpu@1000` (`LARGE_NORMAL=<dir>@<step>` picks another).
The site offers Large only when that folder is built.

The 2a player is in `models/mixed_player`: `scripts/build_mixed.sh
--overwrite` builds it from `~/schnaps_mixed_big_gpu@500`, the one network
of step 2a (`MIXED_NET=<dir>@<step>` picks another checkpoint). It loads
as arch `schnaps_web.player_one` (`game/player_one.py`): the site player,
with the same network in all four parts, run once per move. The site
offers 2a only when that folder is built.

Settings are environment variables `SCHNAPS_WEB_<NAME>`, for example
`SCHNAPS_WEB_BOT_DELAY=0.5` (seconds before each bot move),
`SCHNAPS_WEB_DEAL_PAUSE=5` or `SCHNAPS_WEB_PORT=8000`. The full list is in
`server/schnaps_web/config.py`. `SCHNAPS_WEB_BOTS=basic,2a` (names or
labels: `Bologna,Verona`) offers and loads only those bots; unset, every
built one (the Docker image sets Bologna and Verona). `SCHNAPS_WEB_LOGIN_RATE=10` allows at most
10 logins or registrations per address in any minute (more get "too many
attempts"); it is off (0) unless set, as on the LAN.

**Setting the admin password** (makes the `admin` account the first time,
resets its password later and logs its devices out). It asks for the
password twice, at least 10 characters, and stores only its hash, like
every other account's. On the laptop:

```powershell
wsl -d Ubuntu -- bash -c ". /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/env.sh && cd /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/server && python -m schnaps_web.tools.set_admin"
```

On the server, from `~/schnaps`, while the site runs:

```bash
docker compose exec schnaps python -m schnaps_web.tools.set_admin
```

## The Docker image (for a public server)

`deploy/` packages the site for a server on the internet
(docs/hosting-options.md has the options, prices and reasons):

- `deploy/Dockerfile`: one image with the built client, pyspiel compiled
  from the local `Docker/open_spiel` tree (uncommitted changes included),
  the models and the server. It serves plain HTTP on 8000, with at most
  8 tables, at most 10 logins per address and
  minute. The database is `/data/db/schnaps.db` in the `/data` volume.
- `deploy/Dockerfile.dockerignore`: the only files the build sees.
- `deploy/docker-compose.yml` and `deploy/Caddyfile`: the image behind
  Caddy, which gets the Let's Encrypt certificate and serves HTTPS.

**Build** (Docker Desktop running; about 15 minutes the first time, while
pyspiel compiles), from `schnaps-web/` in PowerShell. The build context is
the parent folder, so it sees `open_spiel/` too:

```powershell
docker build -f deploy/Dockerfile -t schnaps-web ..
```

On Linux, with the site in `Schnapser/` next to `open_spiel/`:

```bash
scripts/build_image.sh
```

The image holds every bot's model but offers only **Bologna and Verona**;
`-e SCHNAPS_WEB_BOTS=Bologna,Verona,Napoli` on `docker run` (or
`SCHNAPS_BOTS=...` in the server's `.env`) offers others, without
rebuilding.

**Try it on the laptop** (its own database in a Docker volume, not
`data/db`; the bots load for about a minute and a half), then open
<http://localhost:8000>:

```powershell
docker run --rm -p 8000:8000 -v schnaps-data:/data schnaps-web
```

Don't run it on port 8000 while `start_site.sh` is running, and never point
two sites at the same `schnaps.db`.

**On the server** (a Linux VPS with Docker): copy the image and the two
files, set the domain, start. The domain's DNS must point at the server,
with ports 80 and 443 open.

The server runs a named image, never `:latest`: build it with
`scripts/build_image.sh -t schnaps-web:$(git describe --tags)`
(`docs/deploy-cycle.md`, step 1), then:

```powershell
docker save schnaps-web:<tag> | ssh user@server docker load
scp deploy/docker-compose.yml deploy/Caddyfile user@server:schnaps/
```

```bash
cd ~/schnaps
echo SCHNAPS_DOMAIN=schnaps.example.eu > .env
echo SCHNAPS_TAG=v1.0-3-g9ee0d1a >> .env   # git describe --tags of the image (docs/deploy-cycle.md)
mkdir -p data/db && sudo chown -R 1000:1000 data
docker compose up -d
docker compose exec schnaps python -m schnaps_web.tools.set_admin   # once
```

To keep the laptop's accounts and ratings, stop the site and copy
`data/db/schnaps.db` to the server's `schnaps/data/db/` before the first
start, or log in as `admin` on the server and upload it.

**Updating the image** (the whole cycle, step by step: `docs/deploy-cycle.md`) keeps everything: the database lives in `data/`
on the server (the `/data` volume), not in the image. Before an update,
the admin can still download a copy from the lobby, as a backup:

```bash
docker load < schnaps-web-<tag>.tar.gz   # or docker save ... | ssh ... docker load
# set SCHNAPS_TAG=<tag> in .env
docker compose up -d                     # recreates the site with the new image
```

The copies the uploads replaced pile up in `data/db/backups/`; delete old
ones by hand.

## Playing from other devices on the LAN

The site runs inside WSL2, which sits behind its own network address, so
phones and other computers can't reach it directly. On Windows 10 you need
a port forward and a firewall rule. Both are Windows settings, so run them
yourself in an **Administrator** PowerShell:

```powershell
$ip = (wsl -d Ubuntu -- hostname -I).Trim().Split()[0]
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=$ip
New-NetFirewallRule -DisplayName "Schnaps site" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

Other devices then open `http://<laptop IP>:8000`. `ipconfig` shows the
laptop's IP under the Wi-Fi adapter. WSL's address can change after a
restart; if the site stops answering from other devices, refresh the
forward:

```powershell
netsh interface portproxy delete v4tov4 listenport=8000 listenaddress=0.0.0.0
$ip = (wsl -d Ubuntu -- hostname -I).Trim().Split()[0]
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=$ip
```

To undo both settings:

```powershell
netsh interface portproxy delete v4tov4 listenport=8000 listenaddress=0.0.0.0
Remove-NetFirewallRule -DisplayName "Schnaps site"
```

Anyone on your network can open the site and play as a guest; the
account passwords only protect names and ratings (the site uses plain
HTTP, so they are not secret on the network: don't reuse a real
password). Keep the firewall rule on the **Private** profile, so it
applies only on your home network.

**On a phone, hold it sideways.** In landscape (any screen at most 500 px
tall) the felt fills the screen under a slim header and scales to fit, down
to 640 × 360; the call buttons, the deal's result and the Show/Resign bar
float over the felt, and the scoreboard, seats and score sheet are below it.
Held upright, the page asks you to turn the phone. (CSS: the `max-height:
500px` blocks at the end of `site.css` and `gui/games/schnaps/schnaps.css`.)

## Install on Android

The site is an installable web app (`client/public/manifest.webmanifest`
and the service worker `client/public/sw.js`). Open it **over HTTPS** in
Chrome (the public server, see the Docker image above), then menu ⋮ →
**Install app**: it gets a home-screen icon and opens in its own window
without the address bar. Over plain HTTP on the LAN address
(`http://<laptop IP>:8000`) Chrome only offers a shortcut, which opens
in a normal tab with the address bar: the same limitation as the
microphone. Changing `"display": "standalone"` to `"fullscreen"` in the
manifest would also hide Android's status bar.

The service worker never touches `/api/`, `/ws/` or anything but GET:
pages come from the network (the last one is shown offline), the hashed
build files and the pictures from its cache. The icons are drawn in
`client/public/icons/icon.svg` and `icon-maskable.svg`;
`bash scripts/make_icons.sh` renders the PNGs from them with headless
Chrome.

## Tests

```powershell
wsl -d Ubuntu -- bash /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/test.sh
```

They cover:

- scoring, sets, the match and dealer rotation (`tests/test_match.py`);
- whole deals and the privacy of each seat's view (`tests/test_deal.py`);
- bids in the view, call labels and their chances, the all-cards reveal
  (`tests/test_deal.py`);
- the API and WebSocket: seats, permissions, privacy, a human move, a
  complete match between bots, bot names, and the admin's read-only
  all-cards view (`tests/test_app.py`);
- each table's language: Italian by default, carried to the lobby list,
  players, spectators and the admin's view (`tests/test_lang.py`);
- accounts, device keys, the database file and the one-time import of
  the old JSON files, Elo, which sets are rated (guests, seat changes, the
  same pair), the set log, a rated bots-only match and the login rate limit
  (`tests/test_ratings.py`);
- the admin account, the database download and upload, the files an
  upload refuses, the backup it keeps and its size limit, the account list
  and password reset, and the `set_admin` command (`tests/test_admin.py`);
- the accounts a device remembers and who plays in a tab
  (`client/src/net/accounts.test.ts`), rating labels and the account
  errors (`client/src/table/labels.test.ts`);
- the translation table (`client/src/i18n/strings.test.ts`, run with
  `node --test`; `test.sh` runs it after the server tests when it gets no
  arguments): every string in every language with the same parameters, the
  Italian card names, Pass/Weiter/Via, move buttons and server errors.

## Languages

The site speaks **Italian** (preselected), **German** and **English**
(the base language: a missing translation falls back to it).

- **The language belongs to the table.** Pick it in the lobby before
  **Start table**. Everyone at that table, players and spectators (also the
  admin's all-cards view), sees that language. The lobby shows the language picked
  there, and the browser remembers it for the next table.
- **Game terms:** Italian and English keep the German names of the suits
  (Herz, Caro, Pik, Kreuz), the contracts (Schnapser, Lomt, Bauern, Jodler,
  Hermort, Normal) and Fleck. Pass is **Weiter** in German and **Via** in
  Italian. The Italian ranks are Asso, Dieci, Re, Cavallo and Nižek (Unter;
  the Slovenian name used in Val Canale).
- **Where the strings are:** all of them are in
  `client/src/i18n/strings.ts`. The server stays language-neutral: it sends
  card codes, action ids, contract names, bids ("Pass") and English error
  messages, and the client translates them. Move buttons are built from the
  action id. Server errors are matched against the `err…` keys.

**To add a string:**

1. Add a key to `STRINGS` in `client/src/i18n/strings.ts` with `en`, `de`
   and `it`. Write a parameter as `{name}`, the same in all three.
2. Show it with `t(lang, 'key', {name: value})`, or in a component under the
   table page with `const tr = useT(); tr('key', {name: value})`
   (`client/src/i18n/lang.tsx`).
3. If the server sends a new error players can trigger, add an `err…` key
   whose `en` is exactly the server's text (`{x}` stands for a value).
4. Run `scripts/test.sh` and rebuild the client.

A new language: add it to `Lang`, `LANGS` and `LANG_NAMES` in
`strings.ts`, give every entry a translation for it (TypeScript lists the
missing ones), and add it to `LANGS` in `server/schnaps_web/table.py`.

## Layout

```
server/schnaps_web/
  app.py        FastAPI: REST API, a WebSocket per table, serves client/dist
  lobby.py      the tables (in memory: they are gone when the server restarts)
  table.py      seats, tokens, the life cycle, the bot driver, rating sets
  match.py      sets, matches, dealer and seat mapping (pure)
  rating.py     pair keys and Elo (pure)
  db.py         users, pair ratings and the set log, in SQLite (data/db/schnaps.db)
  deal.py       one deal on the pyspiel engine; each seat's view
  bots.py       the bot catalog (Bologna, Firenze, Verona, Napoli; Random
                for tests)
  config.py     settings
  game/         copied from the development tree (see below)
  tools/        build_player.py: assembles a player in models/
client/src/
  i18n/         every string in Italian, German and English; the lookup
  lobby/        the lobby page (language picker, player card, ratings)
  table/        the table page: scoreboard, seats, result, score sheet
  net/          REST calls, the table's WebSocket, remembered accounts
  gui/          the table UI, copied from the OpenSpiel GUI
models/basic_player/    the Basic player (four networks plus the bidder)
models/large_player/    the Large player (the bigger Normal network)
models/mixed_player/    the 2a player (one network for every contract)
scripts/        install, build, start, test
deploy/         the Docker image, docker-compose.yml and Caddyfile for a server
```

## Card pictures

The card faces (William Tell pattern) are vector pictures in
`client/public/cards/<rank><suit>.svg`, built by `scripts/svg_cards/run.sh`
from the small pictures `client/public/cards/<rank><suit>.webp` (about
90 × 148 px each, which give the shapes) and a photo of a Piatnik split deck
(its German upper halves, which give smoother colours). The captions (the
seasons on the aces, the names on the Ober and Unter) are text. The rank is A, K, Q (Ober), J (Unter) or T (Zehn); the
suit is c (Kreuz), s (Pik), h (Herz) or d (Caro).

They were cut from `Docker/Pictures/schnapser-1.png` with
`scripts/cut_cards.py`. That sheet shows separate cards on a transparent
background: the rows are, top to bottom, Caro, Herz, Pik and Kreuz; the
columns are, left to right, Zehn, Unter, Ober, König and As. To recut them,
after `pip install pillow` in the venv:

```bash
scripts/run_py.sh ../scripts/cut_cards.py /path/to/schnapser-1.png ../client/public/cards \
  --transparent --rows dhsc --cols TJQKA
```

The script can also cut a photo of the cards on a table, finding,
straightening and trimming each card (its defaults fit the earlier
`Docker/Pictures/Schnapser.png`).

The table draws them through the schnaps skin's `faceImage`
(`client/src/gui/games/schnaps/schnaps_view.ts`). Face-down cards keep the
card library's back.

The suit signs (acorn, leaf, bell, heart) in `client/public/suits/<suit>.svg`
(drawn by hand, `scripts/svg_cards/suits.py`; the older cut `<suit>.png` stay)
replace the French suit glyphs: for the trump in the table's corner, on the
trump-choice buttons and in the 20/40 announcements. They were cut from
`Docker/Pictures/suits.png` (left to right: Kreuz, Pik, Caro, Herz) with:

```bash
scripts/run_py.sh ../scripts/cut_suits.py /path/to/suits.png ../client/public/suits
```

## What was copied from the development tree

The schnaps pieces built during development were **copied** here, so the
site doesn't depend on the development tree. They keep their Apache 2.0
licence headers.

| Here | From (`Docker/open_spiel/open_spiel/...`) |
|---|---|
| `server/schnaps_web/game/view.py` | `python/gui/adapters/schnaps_adapter.py` (as plain functions) |
| `server/schnaps_web/game/bidding.py` | `python/scale/envs/schnaps_bidding.py` |
| `server/schnaps_web/game/player.py` | `python/scale/envs/schnaps_player.py` (arch `schnaps_web.player`) |
| `server/schnaps_web/game/search.py` | `python/scale/envs/schnaps_search.py`, reworked to read a pyspiel state through `game/oracle.py` |
| `server/schnaps_web/game/elena.py` | `python/scale/envs/schnaps_elena.py`, policy only (arch `schnaps_web.elena`, not offered yet) |
| `server/schnaps_web/tools/build_player.py` | `python/scale/examples/schnaps_build_player.py` |
| `client/src/gui/` | `gui/src/games/schnaps/`, `gui/src/cards/`, and the helpers they use. The renderer takes nicknames and draws your seat at the bottom |
| `models/basic_player/` | built from `~/schnaps_normal@4000`, `~/schnaps_forced_{lomt,bauern}@1000` and `~/schnaps_forced_schnapser_r2@500` |
| `models/large_player/` | the same, with `~/schnaps_normal_big_gpu@1000` for the Normal game |
| `models/mixed_player/` | built from `~/schnaps_mixed_big_gpu@500` (step 2a), one network for every contract |

Still used as installed libraries (not copied):

- the pyspiel game engine, `schnaps(max_flecks=2)`;
- the OpenSpiel scale framework, which loads and runs the networks.

Both come from `Docker/open_spiel` (its venv and `build/python`).

## Not done yet

- Elena as a selectable bot: one entry in `bots.py`.
- Saving tables across restarts (accounts and ratings are saved).
- A history page from the set log (the `sets` table in `data/db/schnaps.db`).
- Chat.
