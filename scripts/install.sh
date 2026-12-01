#!/bin/bash
# One-time setup (Linux or WSL Ubuntu). Needs, from apt:
#   build-essential cmake ninja-build python3-dev python3-venv python3-pip
#   nodejs npm   (or Node 22 through nvm, installed here when node is missing)
# It makes the open_spiel venv with the site's Python packages, fetches
# OpenSpiel's C++ dependencies and builds pyspiel (scripts/build_pyspiel.sh).
set -e
SITE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPEN_SPIEL="${OPEN_SPIEL:-$(cd "$SITE/../open_spiel" && pwd)}"

if ! command -v node >/dev/null; then
  export NVM_DIR="$HOME/.nvm"
  if [ ! -s "$NVM_DIR/nvm.sh" ]; then
    curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
  fi
  . "$NVM_DIR/nvm.sh"
  nvm install 22
fi
node --version

VENV="$OPEN_SPIEL/venv"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -r "$SITE/deploy/requirements.txt" pytest httpx

(cd "$OPEN_SPIEL" && OPEN_SPIEL_INSTALL_SYSTEM_DEPS=0 bash install.sh)
bash "$SITE/scripts/build_pyspiel.sh"
