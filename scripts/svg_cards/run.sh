#!/bin/sh
# Rebuilds the card faces client/public/cards/<rank><suit>.svg.
#   scripts/svg_cards/run.sh /path/to/Schnapskarten_schnapsen.jpg
# Needs: pip install opencv-python-headless scipy vtracer pillow
# The shapes come from the small pictures client/public/cards/*.webp; the
# photo of the Piatnik split cards (German upper half) only smooths colours.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
export WORK=${WORK:-/tmp/svgcards}
mkdir -p "$WORK"
cp "$1" "$WORK/sheet.jpg"
cd "$WORK"
python3 "$HERE/find_cards.py"     # the 20 cards in the photo
python3 "$HERE/rectify.py"        # straightened, one per card
python3 "$HERE/recon.py"         # frame, rough diagonal, centre
python3 "$HERE/refine.py"         # frame, diagonal split, centre
python3 "$HERE/recon2.py"         # double-ended German faces (courts, tens)
python3 "$HERE/recon_ace.py"      # aces (partial; only colours are used)
python3 "$HERE/align.py"          # photo onto the old pictures
python3 "$HERE/hybrid.py" 4       # old shapes + photo colours
SC=1.2 python3 "$HERE/trace.py" "$HERE/../../client/public/cards"
