# Updating the real site: build, upload, restart

The short cycle for putting a new version on the server. The background is in
the README ("The Docker image") and `docs/hosting-options.md`; the first-time
server setup is in `deploy/docker-compose.yml`.

Below, `deploy@your-server` is the server's SSH login and `~/schnaps` is the
folder on the server that holds `docker-compose.yml`, `Caddyfile`, `.env` and
`data/`. Replace both with yours.

## 0. On the laptop: build the client (to try it locally)

The client's sources are `client/src/` and the static files in
`client/public/` (card faces `client/public/cards/<rank><suit>.svg`, suit
signs `client/public/suits/<suit>.svg`). `client/dist/` is only the build
output: it is not in git, and it keeps the old files until you build again.
The build compiles the sources and copies `client/public/` into
`client/dist/`:

```bash
cd ~/git/Schnapser
bash scripts/build_client.sh   # npm install the first time, then npm run build
ls client/dist/cards           # now the .svg faces (the old .webp stay too)
```

Then the local server serves the new client (see the README, "Running it"). The image in step 1 does not use this `client/dist/`: it builds the
client again from `client/` inside Docker, so a change in `client/public/` or
`client/src/` reaches the site even if you skip this step.

## 1. On the laptop: build the image

From the site's checkout, with `open_spiel/` (branch `schnaps`) next to it and
the three models in `models/`:

```bash
cd ~/git/Schnapser
git pull --ff-only
scripts/build_image.sh
```

The image is `schnaps-web:latest`. It takes the `open_spiel/` tree and
`models/` as they are on disk, uncommitted changes included. Only the changed
layers are rebuilt; the first build compiles pyspiel (about 15 minutes).

Optional, try it first on another port (the site needs about a minute to load
the bots):

```bash
docker run --rm -p 8010:8000 -v schnaps-test:/data schnaps-web
# open http://localhost:8010, Ctrl-C to stop, then: docker volume rm schnaps-test
```

## 2. Back up the database (from the laptop)

The database stays on the server across updates, but keep a copy before
every update. Either the admin's **Download** button in the lobby, or:

```bash
ssh deploy@your-server 'cd ~/schnaps && ./backup.sh'
scp "deploy@your-server:schnaps/data/nightly/*" ~/schnaps-backups/
```

## 3. Upload the image

First keep the running version on the server, so you can go back to it:

```bash
ssh deploy@your-server 'docker tag schnaps-web:latest schnaps-web:previous'
```

Then stream the new image straight into the server's Docker (a few hundred
MB):

```bash
docker save schnaps-web:latest | gzip | ssh deploy@your-server 'gunzip | docker load'
```

Or as a file, which you can keep as the previous version:

```bash
docker save schnaps-web:latest | gzip > schnaps-web.tar.gz
scp schnaps-web.tar.gz deploy@your-server:schnaps/
ssh deploy@your-server 'docker load < ~/schnaps/schnaps-web.tar.gz'
```

If `deploy/docker-compose.yml` or `deploy/Caddyfile` changed, copy them too:

```bash
scp deploy/docker-compose.yml deploy/Caddyfile deploy@your-server:schnaps/
```

## 4. Restart the site (on the server)

```bash
ssh deploy@your-server
cd ~/schnaps
docker compose up -d          # recreates the site with the new image
docker compose ps             # "healthy" after about a minute and a half
docker compose logs --tail 30 schnaps
docker image prune -f         # drops untagged images (keeps :previous)
```

Running tables are lost at the restart (tables live in memory); accounts,
ratings and the set log are kept in `data/db/schnaps.db`. Pick a moment when
nobody is playing.

## Going back to the previous version

On the server, with the `previous` tag from step 3:

```bash
cd ~/schnaps
docker tag schnaps-web:previous schnaps-web:latest
docker compose up -d
```

If the new version damaged the database, load the copy from
step 2 with the admin's **Upload…** button.

## Notes

- **Which bots:** the image offers Bologna and Verona. Firenze and Napoli are
  in the image but off; to offer them, put
  `SCHNAPS_BOTS=Bologna,Verona,Firenze` (or `...,Napoli`) in `~/schnaps/.env`
  and run `docker compose up -d`. No rebuild needed. Each extra bot costs
  memory and start-up time (the compose file limits the site to 3 GB).
- **Voice messages** need HTTPS (or `localhost`). Caddy serves the site over
  HTTPS, so they work on the real site, not on `http://<lan address>:8000`.
- **Admin password** after a fresh server: `docker compose exec schnaps
  python -m schnaps_web.tools.set_admin`.
