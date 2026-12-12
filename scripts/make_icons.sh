#!/bin/bash
# Renders the app icons (client/public/icons/*.png) from icon.svg and
# icon-maskable.svg with headless Chrome or Chromium (CHROME to pick one).
# Run it after changing either SVG; the PNGs are committed.
set -e
ICONS="$(cd "$(dirname "$0")/../client/public/icons" && pwd)"
CHROME="${CHROME:-$(command -v google-chrome chromium chromium-browser | head -1)}"
[ -n "$CHROME" ] || { echo "no Chrome or Chromium found (set CHROME)" >&2; exit 1; }
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# render <svg> <size> <png>: the SVG filling a size x size page, transparent
# outside the art.
render() {
  cat > "$TMP/page.html" <<EOF
<!doctype html><style>html,body{margin:0;background:transparent}
img{display:block;width:${2}px;height:${2}px}</style><img src="file://$ICONS/$1">
EOF
  "$CHROME" --headless --disable-gpu --no-sandbox --hide-scrollbars \
    --allow-file-access-from-files --default-background-color=00000000 \
    --window-size="$2,$2" --screenshot="$ICONS/$3" "file://$TMP/page.html" 2>/dev/null
  echo "$3"
}

render icon.svg 32 favicon-32.png
# iOS rounds the corners itself and fills transparency with black.
render icon-maskable.svg 180 apple-touch-icon.png
render icon.svg 192 icon-192.png
render icon.svg 512 icon-512.png
render icon-maskable.svg 512 icon-maskable-512.png
