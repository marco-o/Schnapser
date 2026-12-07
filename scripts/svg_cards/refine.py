"""Refines each card's diagonal and centre so that the seam between the
photo (above the diagonal) and the turned copy (below) is continuous."""
import cv2, numpy as np, json
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
from scipy.ndimage import map_coordinates
G = json.load(open(WORK + '/geom.json'))
for n, g in G.items():
    if n[0] == 'A': continue
    img = cv2.imread(f'{WORK}/{n}.png').astype(np.float32); H, W = img.shape[:2]
    L, R, T = g['L'], g['R'], g['T']
    # start from the frame-relative diagonal shared by the deck's print
    TENS = {'Th': (574, 185), 'Td': (533, 192), 'Ts': (574, 179), 'Tc': (539, 193)}
    yl0, yr0 = TENS.get(n, (T + 520, T + 177))
    cx0 = (L + R) / 2
    xs = np.arange(L + 15, R - 15, 2).astype(np.float32)
    def sample(x, y):
        return np.stack([map_coordinates(img[..., c], [y, x], order=1) for c in range(3)], -1)
    # 1. the drawn diagonal: darkest grey line near the start
    u8 = img.astype(np.uint8)
    hsv = cv2.cvtColor(u8, cv2.COLOR_BGR2HSV); gr = cv2.cvtColor(u8, cv2.COLOR_BGR2GRAY).astype(int)
    paper = cv2.medianBlur(gr.astype(np.uint8), 31).astype(int)
    lm = (((paper - gr) > 20) & (hsv[..., 1] < 100)).astype(np.float32)
    lb = (-1, 0, 0)
    xi = xs.astype(int)
    for yl in range(yl0 - 14, yl0 + 15):
        for yr in range(yr0 - 14, yr0 + 15):
            yy = np.round(yl + (yr - yl) * (xs - L) / (R - L)).astype(int)
            sc = lm[yy, xi].mean()
            if sc > lb[0]: lb = (sc, yl, yr)
    best = (1e9, None)
    for o in range(-14, 5):
        yl, yr = lb[1] + o, lb[2] + o
        if True:
            s = (yr - yl) / (R - L)
            ny = 1 / np.sqrt(1 + s*s); nx = -s * ny       # unit normal pointing below
            yline = yl + s * (xs - L)
            a = sample(xs - 4*nx, yline - 4*ny)            # above, from the photo
            for cx in np.arange(cx0 - 6, cx0 + 6.5, 1.0):
                cy = yl + s * (cx - L)
                bx, by = xs + 4*nx, yline + 4*ny          # below: take from the turned copy
                b = sample(2*cx - bx, 2*cy - by)
                keep = yline < cy                          # top half only
                if keep.sum() < 20: continue
                e = np.abs(a[keep] - b[keep]).mean()
                if e < best[0]: best = (e, (yl, yr, float(cx)))
    e, (yl, yr, cx) = best
    g.update(yl=yl, yr=yr, cx=cx, dyl=lb[1], dyr=lb[2], seam=round(float(e), 2))
    print(n, yl, yr, cx, round(e, 2), 'line', round(lb[0], 2))
json.dump(G, open(WORK + '/geom.json', 'w'), indent=1)
