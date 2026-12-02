#!/bin/bash
# Builds open_spiel/build/python/pyspiel.so (the C++ engine with the schnaps
# game), as deploy/Dockerfile does. Repeat after changing C++ in open_spiel.
# JOBS=<n> parallel compile jobs (each takes about 1 GB of RAM; default 2).
set -e
. "$(dirname "$0")/env.sh"
cd "$OPEN_SPIEL"
cmake -S open_spiel -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython3_EXECUTABLE="$(command -v python)" \
  -DOPEN_SPIEL_ENABLE_JAX=OFF -DOPEN_SPIEL_ENABLE_PYTORCH=OFF
ninja -C build -j "${JOBS:-2}" python/pyspiel.so
