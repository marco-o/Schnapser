# The admin account

The account named `admin` has three extra powers, available in the lobby
once logged in as `admin`:

- **Download / Upload…** the whole database (under the admin's name).
- **Reset a password…** of any other account (under the admin's name).
- **All cards** on each table: the table read-only with every hand face up.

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

## Good to know

- **Forgotten password:** run the command again. No old password is needed.
- **Uploads keep the admin as it was.** Uploading a database never changes the
  admin's password, and devices logged in as `admin` stay logged in. If the
  site had no admin before the upload, the uploaded file's `admin` account is
  used, if it has one.
- **Backups:** each upload first copies the current database to
  `data/db/backups/schnaps-<UTC time>.db`. Old copies are never deleted
  automatically.
- **Image updates keep everything:** the database lives in `data/` on the
  server (the `/data` volume), not in the image.
