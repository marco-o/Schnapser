"""Builds card SVGs: a clean vector frame, suit symbols and captions,
with the figure artwork vectorized from the raster card."""
import io, os, re, sys
import numpy as np
import vtracer
from PIL import Image

PUB = sys.argv[1]           # client/public
ONLY = sys.argv[2:]
W, H = 89, 147              # source px; the SVG uses the same units (viewBox)
CX, CY = W / 2, H / 2
FONT = "'Times New Roman',Times,serif"

def suit_symbol(s, sid):
    """The suit SVG as a <symbol>, ids prefixed so several can coexist."""
    src = open(f'{PUB}/suits/{s}.svg').read()
    inner = re.search(r'<svg[^>]*>(.*)</svg>', src, re.S).group(1)
    inner = re.sub(r'id="(\w+)"', lambda m: f'id="{sid}{m.group(1)}"', inner)
    inner = re.sub(r'url\(#(\w+)\)', lambda m: f'url(#{sid}{m.group(1)})', inner)
    return f'<symbol id="{sid}" viewBox="0 0 100 100">{inner}</symbol>'

def use(sid, x, y, w, h=None, rot=0):
    h = h or w
    t = f' transform="rotate({rot} {x+w/2:.2f} {y+h/2:.2f})"' if rot else ''
    return f'<use href="#{sid}" x="{x}" y="{y}" width="{w}" height="{h}"{t}/>'

def both_halves(g):
    """The element and its copy turned 180 degrees (double-ended card)."""
    return g + f'<g transform="rotate(180 {CX} {CY})">{g}</g>'

FRAME = (f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="5" fill="#fff" stroke="#8a8a8a" stroke-width="0.9"/>')
DIVIDER = f'<path d="M1.5 {CY}H{W-1.5}" stroke="#9a9a9a" stroke-width="0.8"/>'

def trace_art(card, blanks, scale=4):
    """Vectorizes the card picture with the given boxes (source px) blanked,
    frame lines and divider removed; returns the SVG paths, in source units."""
    im = Image.open(f'{PUB}/cards/{card}.webp').convert('RGBA')
    bg = Image.new('RGBA', im.size, 'white'); bg.alpha_composite(im)
    a = np.array(bg.convert('RGB')).astype(np.int32)
    lo, hi = a.min(2), a.max(2)
    a[(lo > 200) & (hi - lo < 30)] = 255            # paper to pure white
    m = np.zeros(a.shape[:2], bool)
    m[:3, :] = m[-3:, :] = True; m[:, :3] = m[:, -3:] = True
    m[int(CY)-1:int(CY)+2, :] = True
    for x0, y0, x1, y1 in blanks:
        for (a0, b0, a1, b1) in [(x0, y0, x1, y1), (W-x1, H-y1, W-x0, H-y0)]:
            m[int(b0):int(np.ceil(b1)), int(a0):int(np.ceil(a1))] = True
    # Keep art that crosses the divider: only blank its grey pixels.
    grey = (hi - lo < 25) & (lo > 110)
    line = np.zeros_like(m); line[int(CY)-1:int(CY)+2, :] = True
    m = (m & ~line) | (line & grey)
    a[m] = 255
    big = Image.fromarray(a.astype(np.uint8)).resize((W*scale, H*scale), Image.LANCZOS)
    buf = io.BytesIO(); big.save(buf, 'png')
    svg = vtracer.Config(filter_speckle=12, color_precision=6, layer_difference=20,
                         corner_threshold=60, path_precision=1).convert_bytes(buf.getvalue(), 'png')
    paths = re.findall(r'<path[^>]*/>', svg)
    keep = []
    for p in paths:
        f = re.search(r'fill="#([0-9A-Fa-f]{6})"', p)
        if f:
            rgb = [int(f.group(1)[i:i+2], 16) for i in (0, 2, 4)]
            if min(rgb) > 200 and max(rgb) - min(rgb) < 40:   # paper-coloured halo
                continue
        keep.append(p)
    return f'<g transform="scale({1/scale})">{"".join(keep)}</g>'

def card_svg(defs, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}">'
            f'<defs>{defs}</defs>{FRAME}{body}</svg>\n')

def caption_v(text, x, y0, y1):
    """Vertical caption reading top to bottom, as on the Ober and Unter."""
    return (f'<text transform="translate({x} {(y0+y1)/2}) rotate(90)" text-anchor="middle" '
            f'font-family="{FONT}" font-weight="bold" font-size="5.2" textLength="{y1-y0}" '
            f'lengthAdjust="spacingAndGlyphs" fill="#222">{text}</text>')

def caption_h(text, cy):
    return (f'<text x="{CX}" y="{cy}" text-anchor="middle" font-family="{FONT}" '
            f'font-weight="bold" font-size="5.6" fill="#222">{text}</text>')

# ---- Ten of acorns: entirely redrawn --------------------------------------
Y, YD, R, RD, G, GD, INK = '#f6d417', '#e0b80c', '#d42a1a', '#6e140c', '#22a046', '#0b5524', '#3b2412'

def acorn_pip(cy):
    """A sideways acorn, nut to the left, its cup at x 20..31 (left column)."""
    return (f'<path d="M8 {cy-4.3}H21V{cy+4.3}H8A4.3 4.3 0 0 1 8 {cy-4.3}Z" fill="url(#nut)" stroke="{INK}" stroke-width=".4"/>'
            f'<path d="M17.5 {cy-4.3}H21V{cy+4.3}H17.5Z" fill="{R}"/>'
            f'<ellipse cx="25" cy="{cy}" rx="5.6" ry="6.2" fill="url(#cup)" stroke="{INK}" stroke-width=".4"/>'
            f'<path d="M22 {cy-5}Q20.3 {cy} 22 {cy+5}M25 {cy-6}Q23.3 {cy} 25 {cy+6}" fill="none" stroke="{GD}" stroke-width=".5"/>')

def ten_c():
    col = ''.join(acorn_pip(12.5 + i * 10.6) for i in range(5))
    pips = col + f'<g transform="translate({W} 0) scale(-1 1)">{col}</g>'
    stem = ''.join(f'<path d="M{CX} {y}L{CX-13} {y+4}M{CX} {y}L{CX+13} {y+4}" stroke="#b9b2ae" '
                   f'stroke-width=".35" fill="none"/>' for y in range(17, 70, 4))
    stem += f'<path d="M{CX} 16V{CY}" stroke="#7a2a1a" stroke-width=".9"/>'
    x = (f'<text x="{CX}" y="16" text-anchor="middle" font-family="{FONT}" font-weight="bold" '
         f'font-size="12" fill="#111">X</text>')
    defs = (f'<linearGradient id="nut" x1="0" y1="0" x2="0" y2="1"><stop offset=".45" stop-color="{Y}"/>'
            f'<stop offset=".5" stop-color="{R}"/><stop offset="1" stop-color="{RD}"/></linearGradient>'
            f'<linearGradient id="cup" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{G}"/>'
            f'<stop offset="1" stop-color="{GD}"/></linearGradient>')
    return card_svg(defs, both_halves(stem + pips + x) + DIVIDER)

# ---- Courts and aces: traced figure + clean symbols and captions ----------
COURT = {  # card: (suit, caption, symbol box, caption box)
    'Qc': ('c', 'Wilhelm Tell', (6, 3, 28, 34), (78, 5, 85, 36)),
}

def court(card):
    s, cap, (sx0, sy0, sx1, sy1), (cx0, cy0, cx1, cy1) = COURT[card]
    art = trace_art(card, [(sx0, sy0, sx1, sy1), (cx0, cy0, cx1, cy1)])
    sym = use('S', sx0, sy0, sx1 - sx0, sy1 - sy0)
    txt = caption_v(cap, (cx0 + cx1) / 2 + 1.8, cy0 + 1, cy1 - 1)
    return card_svg(suit_symbol(s, 'S'), art + DIVIDER + both_halves(sym + txt))

BUILD = {'Tc': ten_c, **{c: (lambda c=c: court(c)) for c in COURT}}
for c, f in BUILD.items():
    if ONLY and c not in ONLY:
        continue
    out = f'{PUB}/cards/{c}.svg'
    open(out, 'w').write(f())
    print(c, os.path.getsize(out))
