#!/bin/bash
# Builds the Docker image schnaps-web:latest (deploy/Dockerfile) on Linux,
# from the folder holding this site and open_spiel/ side by side. The image
# offers Bologna and Verona unless SCHNAPS_WEB_BOTS says otherwise at run
# time (the top of deploy/Dockerfile).
#
#   scripts/build_image.sh [extra docker build options, e.g. --build-arg JOBS=4]
set -e
SITE="$(cd "$(dirname "$0")/.." && pwd)"
PARENT="$(dirname "$SITE")"
NAME="$(basename "$SITE")"
[ -d "$PARENT/open_spiel/open_spiel" ] || { echo "no open_spiel/ next to $NAME/" >&2; exit 1; }
case "$NAME" in
  schnaps-web|Schnapser) ;;
  *) echo "deploy/Dockerfile.dockerignore lets through schnaps-web/ or Schnapser/, not $NAME/" >&2; exit 1 ;;
esac
VERSION="$(git -C "$SITE" describe --tags --always --dirty 2>/dev/null || echo unknown)"
exec docker build -f "$SITE/deploy/Dockerfile" --build-arg SITE="$NAME" --build-arg VERSION="$VERSION" \
  -t schnaps-web:latest "$@" "$PARENT"
