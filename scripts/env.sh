# Sourced by the other scripts: the open_spiel venv and import paths.
# SITE is this repository; OPEN_SPIEL is the OpenSpiel tree next to it
# (../open_spiel), unless OPEN_SPIEL is already set.
SITE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPEN_SPIEL="${OPEN_SPIEL:-$(cd "$SITE/../open_spiel" && pwd)}"
. "$OPEN_SPIEL/venv/bin/activate"
export PYTHONPATH="$SITE/server:$OPEN_SPIEL:$OPEN_SPIEL/build/python"
export JAX_PLATFORMS=cpu

# Node for the client build: nvm's when installed, else the system's.
load_node() {
  export NVM_DIR="$HOME/.nvm"
  if [ -s "$NVM_DIR/nvm.sh" ]; then
    . "$NVM_DIR/nvm.sh" >/dev/null
  fi
  command -v node >/dev/null || { echo "node not found (scripts/install.sh)" >&2; return 1; }
}
