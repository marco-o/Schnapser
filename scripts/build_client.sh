#!/bin/bash
# Builds the browser client into client/dist (needs Node 22: scripts/install.sh).
set -e
. "$(dirname "$0")/env.sh"
load_node
cd "$SITE/client"
[ -d node_modules ] || npm install --no-audit --no-fund
npm run build
