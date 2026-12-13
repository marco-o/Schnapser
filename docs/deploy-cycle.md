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

## 1. On the laptop: name the version and build the image

The image is named after the site's commit, with the output of
`git describe --tags`, so the server always runs a named version instead of
whatever `:latest` was last. On a tagged commit that is the tag itself
(`v1.0`); after it, the tag, the number of commits since and the commit's
hash (`v1.0-3-g9ee0d1a`). Tag a commit (`git tag -a v1.1 -m ...`, then
`git push origin v1.1`) whenever you want a round name; it is not needed for
every deploy.

`git describe --tags` needs at least one tag in the repository. The first
time only:

```bash
git tag -a v1.0 -m "First tagged version" && git push origin v1.0
```

From the site's checkout, with `open_spiel/` (branch `schnaps`) next to it and
the three models in `models/`:

```bash
cd ~/git/Schnapser
git switch master
git pull --ff-only
git status --short                 # should print nothing: commit or stash first
TAG=$(git describe --tags)         # e.g. v1.0-3-g9ee0d1a
echo "$TAG"
```

Then build the image with both tags, `schnaps-web:$TAG` and
`schnaps-web:latest` (`build_image.sh` passes extra options on to
`docker build`):

```bash
scripts/build_image.sh -t "schnaps-web:$TAG"
docker image ls schnaps-web        # the new $TAG and latest, same IMAGE ID
```

Without the script, the same build is (run from `~/git`, the folder that holds
`Schnapser/` and `open_spiel/`):

```bash
cd ~/git
docker build -f Schnapser/deploy/Dockerfile --build-arg SITE=Schnapser \
  -t "schnaps-web:$TAG" -t schnaps-web:latest .
```

The image takes the `open_spiel/` tree and `models/` as they are on disk,
uncommitted changes included (the name only says which commit of the site
it is: build from a clean checkout). Only the changed layers are rebuilt; the
first build compiles pyspiel (about 15 minutes). A shell that is closed loses
`$TAG`: in `~/git/Schnapser`, set it again with `TAG=$(git describe --tags)`.

To check that the new client is in the image (for example after a change in
`client/public/`):

```bash
docker run --rm "schnaps-web:$TAG" ls /app/client/dist
```

Optional, try it first on another port (the site needs about a minute to load
the bots):

```bash
docker run --rm -p 8010:8000 -v schnaps-test:/data "schnaps-web:$TAG"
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

Stream the tagged image straight into the server's Docker (a few hundred MB):

```bash
docker save "schnaps-web:$TAG" | gzip | ssh deploy@your-server 'gunzip | docker load'
```

Or as a file, which you can keep:

```bash
docker save "schnaps-web:$TAG" | gzip > "schnaps-web-$TAG.tar.gz"
scp "schnaps-web-$TAG.tar.gz" deploy@your-server:schnaps/
ssh deploy@your-server "docker load < ~/schnaps/schnaps-web-$TAG.tar.gz"
```

If `deploy/docker-compose.yml` or `deploy/Caddyfile` changed, copy them too:

```bash
scp deploy/docker-compose.yml deploy/Caddyfile deploy@your-server:schnaps/
```

## 4. Switch the site to the new version (on the server)

`docker-compose.yml` runs `schnaps-web:${SCHNAPS_TAG}`, and `SCHNAPS_TAG`
lives in `~/schnaps/.env` next to `SCHNAPS_DOMAIN`. Note the running version
first, so you know where to go back:

```bash
ssh deploy@your-server
cd ~/schnaps
grep SCHNAPS_TAG .env                    # the running version, e.g. v1.0-1-g82672da
docker image ls schnaps-web              # the new tag should be listed
sed -i '/^SCHNAPS_TAG=/d' .env && echo SCHNAPS_TAG=v1.0-3-g9ee0d1a >> .env   # the new $TAG
docker compose up -d                     # recreates the site with the new image
docker compose ps                        # "healthy" after about a minute and a half
docker compose logs --tail 30 schnaps
```

Check from anywhere that the new client is served, e.g.
`curl -sI https://your.domain/manifest.webmanifest` (content type
`application/manifest+json`).

Running tables are lost at the restart (tables live in memory); accounts,
ratings and the set log are kept in `data/db/schnaps.db`. Pick a moment when
nobody is playing.

Keep the last two or three versions on the server and remove older ones:

```bash
docker image ls schnaps-web
docker image rm schnaps-web:v1.0  # an old version no longer needed
docker image prune -f                    # drops untagged images
```

## Going back to the previous version

On the server, put the previous tag back in `.env` and recreate the site:

```bash
cd ~/schnaps
sed -i '/^SCHNAPS_TAG=/d' .env && echo SCHNAPS_TAG=v1.0-1-g82672da >> .env   # the old version
docker compose up -d
```

If the new version damaged the database, load the copy from
step 2 with the admin's **Upload…** button.

## First switch from `:latest` to tags

A server set up before the tags runs `schnaps-web:latest`. Copy the new
`deploy/docker-compose.yml` to it (step 3), then give the running image a tag
so you can go back to it, and add `SCHNAPS_TAG` to `.env`:

```bash
cd ~/schnaps
docker tag schnaps-web:latest schnaps-web:pre-tags
echo SCHNAPS_TAG=pre-tags >> .env
docker compose up -d                     # same image as before, now by tag
```

From then on, follow steps 1 to 4.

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
