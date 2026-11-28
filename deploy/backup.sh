#!/bin/sh
# A nightly copy of the site's database, for the server's crontab. Put it
# next to docker-compose.yml (~/schnaps) and run it from cron:
#
#   30 3 * * * $HOME/schnaps/backup.sh >> $HOME/schnaps/backup.log 2>&1
#
# It writes data/nightly/schnaps-YYYY-MM-DD.db and keeps the newest KEEP
# copies. The copy is made inside the running container with SQLite's
# backup API, so it is consistent even while people play, and the files
# belong to the container's user like the database itself. Restore one with
# the admin's Upload… button, or see docs/admin.md.
set -eu
KEEP=${KEEP:-30}
cd "$(dirname "$0")"
docker compose exec -T schnaps python - "$KEEP" <<'EOF'
import datetime, pathlib, sqlite3, sys

keep = int(sys.argv[1])
folder = pathlib.Path("/data/nightly")
folder.mkdir(exist_ok=True)
out = folder / f"schnaps-{datetime.date.today()}.db"
src = sqlite3.connect("/data/db/schnaps.db")
dst = sqlite3.connect(out)
src.backup(dst)
dst.close()
src.close()
for old in sorted(folder.glob("schnaps-*.db"))[:-keep]:
  old.unlink()
print(datetime.datetime.now().isoformat(timespec="seconds"), "saved", out)
EOF
