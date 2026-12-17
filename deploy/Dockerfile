# syntax=docker/dockerfile:1
#
# The Schnaps site in one image: the built client, pyspiel from the schnaps
# branch of the OpenSpiel fork, the bots' models and the server. It serves
# plain HTTP on 8000; HTTPS comes from a proxy in front (deploy/Caddyfile).
#
# The build context is the folder that holds both the site (schnaps-web/)
# and open_spiel/ (Docker/), so the image gets the local OpenSpiel tree as it
# is, uncommitted changes included. Only the files
# deploy/Dockerfile.dockerignore lets through are sent. From schnaps-web/, in
# PowerShell:
#
#   docker build -f deploy/Dockerfile -t schnaps-web ..
#
# A site folder with another name (SITE, which the .dockerignore must also
# let through): on Linux, scripts/build_image.sh does it, for a folder
# called Schnapser next to open_spiel.
#
# Run it locally (data in a Docker volume, not in data/db):
#
#   docker run --rm -p 8000:8000 -v schnaps-data:/data schnaps-web
#
# The image holds every bot's model; SCHNAPS_WEB_BOTS (below) picks the ones
# the site offers when it starts, by name or label, comma separated:
#
#   basic (Bologna), large (Firenze), 2a (Verona), napoli (Napoli)
#
# By default Bologna and Verona. Another choice at run time, without
# rebuilding (or in docker-compose.yml's environment):
#
#   docker run --rm -p 8000:8000 -v schnaps-data:/data \
#     -e SCHNAPS_WEB_BOTS=Bologna,Verona,Napoli schnaps-web
#
# Each bot left out saves its memory and its warm-up at start.

ARG PYTHON=3.14
# The site's folder in the build context.
ARG SITE=schnaps-web

# --- 1. the client (client/dist) ----------------------------------------------
FROM node:22-trixie-slim AS client
ARG SITE
# The version the lobby shows (no .git here): scripts/build_image.sh passes
# `git describe --tags`.
ARG VERSION=unknown
ENV SCHNAPS_VERSION=${VERSION}
WORKDIR /src
COPY ${SITE}/client/package.json ${SITE}/client/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ${SITE}/client/ ./
RUN npm run build

# --- 2. pyspiel.so -------------------------------------------------------------
FROM python:${PYTHON}-slim-trixie AS pyspiel
# Parallel compile jobs: each takes about 1 GB of RAM.
ARG JOBS=2
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential cmake ninja-build \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/open_spiel
# The C++ dependencies (abseil-cpp, json, pybind11_abseil, pybind11_json, the
# bridge solver) are already in the local tree, fetched by install.sh, and
# pybind11 sits next to it, so nothing is downloaded here.
COPY open_spiel/pybind11 pybind11
COPY open_spiel/open_spiel open_spiel
RUN cmake -S open_spiel -B build -G Ninja \
      -DCMAKE_BUILD_TYPE=Release \
      -DPython3_EXECUTABLE="$(command -v python)" \
      -DOPEN_SPIEL_ENABLE_JAX=OFF -DOPEN_SPIEL_ENABLE_PYTORCH=OFF \
 && ninja -C build -j "${JOBS}" python/pyspiel.so

# --- 3. the site -----------------------------------------------------------------
FROM python:${PYTHON}-slim-trixie
ARG SITE
RUN useradd --create-home --uid 1000 schnaps \
 && mkdir -p /data/db && chown -R schnaps:schnaps /data
COPY ${SITE}/deploy/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm /tmp/requirements.txt

# The OpenSpiel Python package (the scale framework, the JAX schnaps game)
# and the engine.
COPY open_spiel/open_spiel/__init__.py /opt/open_spiel/open_spiel/__init__.py
COPY open_spiel/open_spiel/python /opt/open_spiel/open_spiel/python
COPY --from=pyspiel /opt/open_spiel/build/python/pyspiel.so /opt/open_spiel/build/python/pyspiel.so

# config.py finds models/ and client/dist next to server/.
COPY ${SITE}/server/schnaps_web /app/server/schnaps_web
COPY ${SITE}/models /app/models
COPY --from=client /src/dist /app/client/dist

# The site's settings (server/schnaps_web/config.py), as decided in
# docs/hosting-options.md section 8: at most 8 tables,
# at most 10 logins or registrations per address and minute; the bots
# offered: Bologna and Verona (see the top of this file).
ENV PYTHONPATH=/app/server:/opt/open_spiel:/opt/open_spiel/build/python \
    PYTHONUNBUFFERED=1 \
    JAX_PLATFORMS=cpu \
    SCHNAPS_WEB_HOST=0.0.0.0 \
    SCHNAPS_WEB_PORT=8000 \
    SCHNAPS_WEB_MAX_TABLES=8 \
    SCHNAPS_WEB_LOGIN_RATE=10 \
    SCHNAPS_WEB_BOTS=basic,2a \
    SCHNAPS_WEB_DB_DIR=/data/db

USER schnaps
WORKDIR /app/server
VOLUME /data
EXPOSE 8000
# The players load and compile for about a minute and a half before the
# site answers.
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/bots', timeout=4)"]
CMD ["python", "-m", "schnaps_web.app"]
