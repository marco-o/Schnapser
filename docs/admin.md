# The admin account

The account named `admin` has five extra powers, available in the lobby
once logged in as `admin`:

- **Download / Upload…** the whole database (under the admin's name).
- **Reset a password…** of any other account (under the admin's name).
- **All cards** on each table: the table read-only with every hand face up.
- **Close table** on each table: closes it for everyone at it.
- **Show the ratings to players**: hides or shows the ratings.

Nobody can register `admin` from the site. You create it, or reset its
password, with a command on the machine that runs the site.

## Setting the admin password

The command asks for the password twice. It needs at least 10 characters. The
first time, it creates the account. After that, it changes the password and
logs `admin` out on every device. Only a hash of the password is stored, as for
every other account. You can run it while the site is running.

### On the laptop (PowerShell)

```powershell
wsl -d Ubuntu -- bash -c ". /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/scripts/env.sh && cd /mnt/c/Users/marco/Documents/git/Docker/schnaps-web/server && python -m schnaps_web.tools.set_admin"
```

### On the server (Docker)

Log in to the server, go to the folder that holds `docker-compose.yml`, and run:

```bash
ssh user@your-server
cd ~/schnaps
docker compose exec schnaps python -m schnaps_web.tools.set_admin
```

In a script, with no terminal to type into, pass the password on standard
input instead. The password then stays in the shell history.

```bash
echo 'the-password' | docker compose exec -T schnaps python -m schnaps_web.tools.set_admin --stdin
```

### On a container platform

Use the platform's own way to run a command in the container, for example
`fly ssh console -C "python -m schnaps_web.tools.set_admin"` on Fly.io. If the
platform has no shell, run the command on the laptop and copy that `schnaps.db`
to the platform's volume before the site starts.

## Resetting someone else's password

For a player who forgot their password: **Reset a password…**, pick the
account, **Reset**, confirm. The site makes a new random 10-character
password (no easily confused characters such as 0/O or 1/l) and shows it
once, ready to copy. Pass it on to the player. The player is logged out on
every device and logs in again with the new password. Ratings and history
stay, as they belong to the account. Players can't yet change the password
themselves, so the new one stays until the next reset. The admin's own
password can't be reset this way; use `set_admin` for it.

## Watching a table with all cards

**All cards** next to a table opens `/watch/<table id>`: every hand face
up, read-only (no seat, no moves). Only the admin's login unlocks it; anyone
else opening that address sees the normal spectator view. An admin who also
plays could peek this way, so keep the admin account with someone trusted.

## Closing a table

Tables stay open until their creator closes them, so a table whose players
left stays in the lobby. **Close table** next to any table (after a
confirmation) closes it for everyone: the players and spectators see it
closed, its bots stop, and it leaves the lobby. A set not finished is not
rated. (`DELETE /api/admin/tables/<id>` with the admin's key.)

## Hiding the ratings

Untick **Show the ratings to players** (under the admin's name) and the
players no longer see any rating: the Ratings list is gone from the lobby,
and the pair ratings on the tables and the rating change at the end of a
set disappear. Sets are still rated meanwhile, so ticking it again shows
the ratings as if they had never been hidden. The admin keeps seeing the
Ratings list, marked as hidden. The switch is stored in the database
(`settings` table), so it survives restarts and travels with a database
download. (`PUT /api/admin/settings {"showRatings": false}` with the
admin's key; `GET /api/settings` reads it.)

## The deal log: why did a bot do that?

Every finished deal is logged in the database (`deals` table), whether or
not its set ends, with:
- each seat's five cards and the trump,
- every move in order, and who made it,
- for each bot bid, the value the bot gave every bid it could make
  (expected points for its pair),
- for a human's Fleck in a Normal game, the bots' estimate of their pair
  winning it.

- for each bot bid also the bot's chance that its pair wins each
  contract, and wins the set after each bid (the set-win function the bots
  bid by, `game/bidding.py`); the deal page also shows each pair's chance
  of winning the set before the deal,
- for every bid, the success chance of each contract the bidder could
  call (from `success_table.json`, what a human's buttons show),
- the tricks: the cards in order, who took each, the 20s and 40s,
- who showed the hand, and whether the admin flagged the deal.

**On the site (admin only):** every deal has a page,
`/deal/<match>/<number>`, with the hands as dealt, every bid next to the
chances behind it, and the tricks. Logged in as admin, the lobby shows the
**Deal log** by set: 50 sets a page (newest first, buttons for older ones),
all of them or only those with a flagged deal (⚑ on the line). Click a set
and its deals show in a table at its right, each opening the deal's page; at the table, the numbers in the score
sheet and "Deal details" in the result open a deal's page. Any seated
player can press **⚑ Flag deal** in the table header to mark the deal
being played (or the one just ended, until the next starts) for the admin
to look at; it shows in the Deal log with "Only flagged".
`GET /api/deals?flagged=1&offset=<k>` and `GET /api/deals/<match>/<number>`
read the same with the admin's key. Nobody else sees the log or the pages.

The newest 5,000 deals are kept, flagged or not. Print them with:

```bash
python -m schnaps_web.tools.deals --contract Lomt --last 5
```

`--table NAME` and `--bot Verona` filter, `--cards` adds the card play
trick by trick, `--json` prints the raw entries. On the server:

```bash
docker compose exec schnaps python -m schnaps_web.tools.deals --bot Verona
```

An entry looks like this (hands as rank + suit: A Z K O U, h c p k):

```
2026-12-02T21:42:15Z  'Log test'  set 2  deal 18
  Schnapser by Rubeus (Verona): Rubeus & Horace won 6  (needed 31/25 before)
  trump Pik, dealer Gast
    Gast              Zc Kc Zp Ak Kk
    Rubeus (Verona)   Ac Ap Op Up Ok
    ...
    Rubeus (Verona)   Schnapser   [Pass +2.66, Schnapser +4.54, Lomt -6.36, Bauern -8.16]
```

The bid the bot chose is the one its rule preferred among those values
(with the set in mind, so not always the highest). Deals played before
this log existed aren't in it.

## Backups on the server

`deploy/backup.sh` copies the database every night to
`data/nightly/schnaps-YYYY-MM-DD.db` and keeps the newest 30. It makes the
copy inside the running container with SQLite's backup API, so it's safe
while people play. Set it up once, as the user that runs the site:

```bash
# from the laptop: scp ...\schnaps-web\deploy\backup.sh deploy@your-server:schnaps/
chmod +x ~/schnaps/backup.sh
~/schnaps/backup.sh                      # try it: "... saved /data/nightly/..."
sudo apt install -y cron                 # Debian's minimal image may lack it
crontab -e                               # add the line below
```

```
30 3 * * * $HOME/schnaps/backup.sh >> $HOME/schnaps/backup.log 2>&1
```

Those copies sit on the same server, so they help after a mistake or a bad
upload, not if the server is lost. Also keep a copy somewhere else, for
example on the laptop, now and then (PowerShell):

```powershell
scp "deploy@your-server:schnaps/data/nightly/*" C:\Users\marco\schnaps-backups\
```

or simply the admin's **Download** button. Before an image update, a
provider snapshot of the whole server (netcup: in the SCP) is cheap
insurance too.

**Restoring:** log in as `admin`, **Upload…**, pick the copy. The site
first saves the current database to `data/db/backups/`, so an upload can
itself be undone the same way.

## Good to know

- **Forgotten password:** run the command again. No old password is needed.
- **Uploads keep the admin as it was.** Uploading a database never changes the
  admin's password, and devices logged in as `admin` stay logged in. If the
  site had no admin before the upload, the uploaded file's `admin` account is
  used, if it has one.
- **Upload backups:** each upload first copies the current database to
  `data/db/backups/schnaps-<UTC time>.db`. Old copies are never deleted
  automatically.
- **Image updates keep everything:** the database lives in `data/` on the
  server (the `/data` volume), not in the image.
