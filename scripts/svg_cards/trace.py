"""Traces the rebuilt cards (WORK/hy_XX.png) into SVG card faces:
vectorized artwork, a clean frame and divider, and captions as text."""
import cv2, numpy as np, re, sys, io, os, json
import vtracer
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
sys.path.insert(0, HERE)
from pips import PIPS, transform
from PIL import Image
OUT = sys.argv[1]; only = sys.argv[2:]
CW, CH = 452, 732           # canonical size of a rebuilt card (frame + 6px)
VB_W, VB_H = 226, 366        # SVG units (half)
INSET = 6
FONT = "'Times New Roman',Times,serif"
SRC = os.environ.get('SRC', 'hy')
CAPS = json.load(open(os.path.join(HERE, 'captions.json'))) if os.path.exists(os.path.join(HERE, 'captions.json')) else {}

def pip_mask(n):
    """Pixels the placed suit signs cover (top half), grown a little."""
    import cairosvg
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CW} {CH}" width="{CW}" height="{CH}">'
           f'<defs>{suit_defs(n)}</defs>'
           + ''.join(f'<use href="#suit_{p[0]}" width="100" height="100" transform="{transform(*p, fill_width=n.startswith("T"))}"/>'
                     for p in PIPS[n]) + '</svg>')
    png = cairosvg.svg2png(bytestring=svg.encode())
    a = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)[..., 3] > 10
    return cv2.dilate(a.astype(np.uint8), np.ones((15, 15), np.uint8)).astype(bool)

def prep(n):
    im = cv2.imread(f'{WORK}/{SRC}_{n}.png')
    im = cv2.resize(im, (CW, CH), interpolation=cv2.INTER_CUBIC)
    f = im.astype(np.float32)
    # white balance on the paper (bright, unsaturated pixels)
    g = f.mean(2); sat = f.max(2) - f.min(2)
    paper = (g > np.percentile(g, 60)) & (sat < 40)
    ref = np.percentile(f[paper], 75, axis=0)
    f = np.clip(f * (250.0 / ref), 0, 255)
    # a little extra saturation (the photo is washed out)
    hsv = cv2.cvtColor(f.astype(np.uint8), cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * float(os.environ.get('SATB', 1.1)), 0, 255)
    f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    g = f.mean(2); sat = f.max(2) - f.min(2)
    f[(g > 200) & (sat < 40)] = 255                 # paper (and pale halos) to white
    lab = cv2.cvtColor(f.astype(np.uint8), cv2.COLOR_BGR2LAB)
    f[(lab[..., 0] > 225) & (np.abs(lab[..., 1].astype(int) - 128) + np.abs(lab[..., 2].astype(int) - 128) < 30)] = 255  # very light, near-neutral tints
    # frame lines and margins
    m = np.zeros((CH, CW), bool)
    E = INSET + 7
    m[:E] = m[-E:] = True; m[:, :E] = m[:, -E:] = True
    grey = (sat < 50) & (g > 90)
    edge = np.zeros_like(m); edge[:16] = edge[-16:] = True; edge[:, :16] = edge[:, -16:] = True
    m |= edge & grey
    mid = CH // 2
    m[mid-2:mid+2] |= grey[mid-2:mid+2]
    # the photo's divider is a thick grey band reaching ~8 px above the
    # middle: paint it over from the artwork around it, so that only the
    # thin drawn divider is left
    band = np.zeros_like(m); band[mid-10:mid+4, E:-E] = True
    line = band & (sat < 50) & (g > 60) & (g < 235)
    if n[0] != 'A' and line.any():
        line = cv2.dilate(line.astype(np.uint8), np.ones((3, 3), np.uint8))
        f = cv2.inpaint(np.clip(f, 0, 255).astype(np.uint8), line, 5, cv2.INPAINT_TELEA).astype(np.float32)
        m[mid-2:mid+2] = False
        m[:E] = m[-E:] = True; m[:, :E] = m[:, -E:] = True
    for (x0, y0, x1, y1, *_ ) in CAPS.get(n, []):   # captions: drawn as text
        for a0, b0, a1, b1 in [(x0, y0, x1, y1), (CW-x1, CH-y1, CW-x0, CH-y0)]:
            m[b0:b1, a0:a1] = True
    if PIPS.get(n):   # suit signs: drawn as vectors, so their old pixels go
        pm = pip_mask(n)
        if n[0] == 'T':   # tens: the whole columns
            for (su, x0, y0, x1, y1, rot, fl) in PIPS[n]:
                if 160 < x0 < 300:   # the middle column: castle/house below, so only the sign's box
                    pm[max(int(y0) - 3, 0):int(y1) + 3, int(x0) - 4:int(x1) + 4] = True
                    continue
                pm[max(int(y0) - 14, 0):(CH // 2 if n in ('Ts', 'Tc') else int(y1) + 16), max(int(x0) - 10, 0):int(x1) + 10] = True
                if n == 'Td':   # the old last bell's ring, below the new column
                    cx = int((x0 + x1) / 2)
                    pm[int(y1):356, cx - 16:cx + 16] = True
        if n[0] in 'KQJ':   # courts: the old sign's whole box
            for (su, x0, y0, x1, y1, rot, fl) in PIPS[n]:
                pm[max(int(y0) - 3, 0):int(y1) + 3, max(int(x0) - 3, 0):int(x1) + 3] = True
        if n[0] == 'A':   # aces: clear both top corners down to the scene
            pm[12:172, 12:178] = True
            pm[12:172, CW - 178:CW - 12] = True
        pm = pm | pm[::-1, ::-1]
        m |= pm
    if n[0] == 'T':          # the X is drawn as text
        x0, y0, x1, y1 = TEN_X
        m[y0:y1, x0:x1] = True; m[CH-y1:CH-y0, CW-x1:CW-x0] = True
    if n in ('Ts', 'Tc'):    # the plant is drawn by hand
        for y0, y1 in [(85, CH // 2), (CH // 2, CH - 85)]:
            m[y0:y1, 165:CW - 165] = True
    f[m] = 255
    return f.astype(np.uint8)

def quantize(img, k=int(os.environ.get('K', 36))):
    """Flat colour regions: smooth, then k-means in Lab."""
    sm = cv2.bilateralFilter(img, 9, 50, 7)
    bl = cv2.GaussianBlur(sm, (0, 0), 2)
    sm = cv2.addWeighted(sm, 1.6, bl, -0.6, 0)
    lab = cv2.cvtColor(sm, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    _, lab_l, cen = cv2.kmeans(lab, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    q = cen[lab_l.ravel()].reshape(img.shape).astype(np.uint8)
    q = cv2.cvtColor(q, cv2.COLOR_LAB2BGR)
    return cv2.medianBlur(q, 3)

def trace_half(img, scale=float(os.environ.get('SC', 1))):
    h, w = img.shape[:2]
    big = cv2.resize(img, (int(w*scale), int(h*scale)), interpolation=cv2.INTER_CUBIC)
    if os.environ.get('QUANT') == '1': big = quantize(big)
    US = float(os.environ.get('US', 1.2))
    if US:   # tighten the soft edges of the upscaled picture
        bl = cv2.GaussianBlur(big, (0, 0), 1.8)
        big = cv2.addWeighted(big, 1 + US, bl, -US, 0)
        big = cv2.bilateralFilter(big, 5, 30, 3)
    P = 80   # a wide white border, so paper is the base layer of the stack
    big = cv2.copyMakeBorder(big, P, P, P, P, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    cv2.imwrite(WORK + '/q.png', big)
    ok, buf = cv2.imencode('.png', big)
    svg = vtracer.Config(hierarchical='stacked', filter_speckle=int(os.environ.get('SP', 8)), color_precision=6, layer_difference=int(os.environ.get('LD', 16)),
                         corner_threshold=60, length_threshold=4.0, splice_threshold=45,
                         path_precision=0).convert_bytes(buf.tobytes(), 'png')
    keep = []
    # stacked layers: white shapes inside the art cover darker parents, so
    # they stay; only the base layer (the paper around everything) goes
    for p in re.findall(r'<path[^>]*/>', svg)[1:]:
        keep.append(p)
    for p in []:
        c = re.search(r'fill="#([0-9A-Fa-f]{6})"', p)
        if c:
            rgb = [int(c.group(1)[i:i+2], 16) for i in (0, 2, 4)]
            if min(rgb) > 225: continue                  # paper
        keep.append(p)
    k = VB_W / (CW * scale)
    return f'<g transform="scale({k:.6f}) translate(-{P} -{P})">{"".join(keep)}</g>'

TEN_X = (195, 22, 258, 86)   # the printed X on the tens (canonical px)
CAP_FS = 13.5   # one font size (SVG units) for every caption

def text_width(t, fs):
    """Natural width of bold Times-like text, in SVG units."""
    from PIL import ImageFont
    try:
        f = ImageFont.truetype('LiberationSerif-Bold.ttf', 200)
    except OSError:
        return fs * 0.5 * len(t)
    return f.getlength(t) * fs / 200

def caption(x0, y0, x1, y1, text, rot):
    """Caption as text in its box (canonical px); rot 0, 90 or -90. Every
    caption has the same font size; a name too long for its box is only
    narrowed, not made smaller."""
    k = VB_W / CW
    x0, y0, x1, y1 = x0*k, y0*k, x1*k, y1*k
    lines = text.split('|')
    fs = CAP_FS
    style = (f'font-family="{FONT}" font-weight="bold" fill="#1e1e1e" text-anchor="middle"')
    def fit(t, room):
        w = text_width(t, fs)
        return f' textLength="{room:.1f}" lengthAdjust="spacingAndGlyphs"' if w > room else ''
    out = ''
    if rot == 0:
        return (f'<text x="{(x0+x1)/2:.1f}" y="{y1 - (y1-y0)*0.25:.1f}" font-size="{fs}"'
                f'{fit(text, (x1-x0)*0.95)} {style}>{text}</text>')
    across = (x1 - x0) / len(lines)        # each line's height, across the card
    for i, t in enumerate(lines):
        # baseline position across the card
        if rot == -90:
            bx = x0 + across * (i + 0.78)
        else:
            bx = x1 - across * (i + 0.78)
        out += (f'<text transform="translate({bx:.1f} {(y0+y1)/2:.1f}) rotate({rot})" '
                f'font-size="{fs}"{fit(t, (y1-y0)*0.95)} {style}>{t}</text>')
    return out

def vine(n):
    """The thin plant in the middle of the tens of leaves and acorns,
    drawn by hand (too fine to trace). Canonical px, top half."""
    cx = CW / 2
    stem = '#7a3b2c' if n == 'Tc' else '#6b5a3a'
    twig = '#9a8c86'
    p = [f'<path d="M{cx} 345C{cx-2} 260 {cx+2} 160 {cx} 88" stroke="{stem}" stroke-width="3" fill="none" stroke-linecap="round"/>']
    for i, y in enumerate(range(118, 345, 24)):
        reach = 62 + 18 * min(i, 5) / 5
        for sgn in (-1, 1):
            ex, ey = cx + sgn * reach, y - 34
            p.append(f'<path d="M{cx} {y}Q{cx + sgn*reach*0.45} {y-6} {ex} {ey}" stroke="{twig}" stroke-width="1.3" fill="none"/>')
            for t in (0.4, 0.65, 0.88):
                bx = cx + sgn * reach * t; by = y - 6 * t - 30 * t * t
                p.append(f'<path d="M{bx:.1f} {by:.1f}l{sgn*7:.1f} -9" stroke="{twig}" stroke-width="1" fill="none" stroke-linecap="round"/>')
    k = VB_W / CW
    return f'<g transform="scale({k:.6f})">{"".join(p)}</g>'

def suit_defs(n):
    used = sorted({p[0] for p in PIPS.get(n, [])})
    out = ''
    for su in used:
        src = open(os.path.join(HERE, '..', '..', 'client', 'public', 'suits', f'{su}.svg')).read()
        inner = re.search(r'<svg[^>]*>(.*)</svg>', src, re.S).group(1)
        inner = re.sub(r'id="(\w+)"', lambda m: f'id="{su}_{m.group(1)}"', inner)
        inner = re.sub(r'url\(#(\w+)\)', lambda m: f'url(#{su}_{m.group(1)})', inner)
        out += f'<symbol id="suit_{su}" viewBox="0 0 100 100" overflow="visible">{inner}</symbol>'
    return out

def pips(n):
    k = VB_W / CW
    return ''.join(f'<use href="#suit_{p[0]}" width="100" height="100" transform="{transform(*p, k=k, fill_width=n.startswith("T"))}"/>'
                   for p in PIPS.get(n, []))

def card(n):
    img = prep(n)
    if n[0] == 'A' or True:
        top = img[:CH // 2]
        half = (vine(n) if n in ('Ts', 'Tc') else '') + trace_half(top) + pips(n)
        art = (f'<g id="h">{half}</g>'
               f'<use href="#h" transform="rotate(180 {VB_W/2} {VB_H/2})"/>')
    i = INSET * VB_W / CW
    frame = (f'<rect x="0.5" y="0.5" width="{VB_W-1}" height="{VB_H-1}" rx="9" fill="#fff"/>'
             f'<rect x="{i:.1f}" y="{i:.1f}" width="{VB_W-2*i:.1f}" height="{VB_H-2*i:.1f}" rx="7" '
             f'fill="none" stroke="#7d7d7d" stroke-width="0.9"/>')
    div = '' if n[0] == 'A' else f'<path d="M{i:.1f} {VB_H/2}H{VB_W-i:.1f}" stroke="#111" stroke-width="0.5"/>'
    caps = ''
    if n[0] == 'T':   # the X: Times bold, cap height as printed (53 px)
        k = VB_W / CW
        c = (f'<text x="{VB_W/2:.1f}" y="{78*k:.1f}" font-size="{80*k:.1f}" font-family="{FONT}" '
             f'font-weight="bold" fill="#111" text-anchor="middle">X</text>')
        caps += c + f'<g transform="rotate(180 {VB_W/2} {VB_H/2})">{c}</g>'
    for (x0, y0, x1, y1, text, rot) in CAPS.get(n, []):
        c = caption(x0, y0, x1, y1, text, rot)
        caps += c + f'<g transform="rotate(180 {VB_W/2} {VB_H/2})">{c}</g>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {VB_W} {VB_H}">'
            f'<defs>{suit_defs(n)}</defs>{frame}{art}{div}{caps}</svg>\n')

names = [c+s for s in 'hdsc' for c in 'ATKQJ']
for n in names:
    if only and n not in only: continue
    path = os.path.join(OUT, f'{n}.svg')
    open(path, 'w').write(card(n))
    print(n, os.path.getsize(path))
