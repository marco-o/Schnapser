"""Aces: the photo's German part above the diagonal, the wedge below it
filled from the older small picture of the same (double-ended) ace."""
import cv2, numpy as np, json
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
G = json.load(open(WORK + '/geom.json'))
PUB = os.path.join(HERE, '..', '..', 'client', 'public')
for n in ['Ah', 'Ad', 'As', 'Ac']:
    g = G[n]; img = cv2.imread(f'{WORK}/{n}.png'); H, W = img.shape[:2]
    L, R, T, yl, yr = g['L'], g['R'], g['T'], g['yl'], g['yr']
    cy = T + 345; B = T + 690
    old = cv2.imread(f'{PUB}/cards/{n}.webp', cv2.IMREAD_UNCHANGED)
    a = old[..., 3:4].astype(np.float32) / 255
    old = (old[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    # old frame (1,1)-(88,146) onto (L,T)-(R,B)
    sx = (R - L) / 87; sy = (B - T) / 145
    M = np.float32([[sx, 0, L - sx], [0, sy, T - sy]])
    up = cv2.warpAffine(cv2.resize(old, None, fx=4, fy=4, interpolation=cv2.INTER_LANCZOS4),
                        np.float32([[sx/4, 0, L - sx], [0, sy/4, T - sy]]), (W, H), flags=cv2.INTER_CUBIC,
                        borderValue=(255, 255, 255))
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = yy - (yl + (yr - yl) / (R - L) * (xx - L))
    cxm = (L + R) / 2
    mir = cv2.flip(img, 1); shift = 2 * cxm - (W - 1)
    mir = cv2.warpAffine(mir, np.float32([[1, 0, shift], [0, 1, 0]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
    res = np.where((d < 0)[..., None], img, mir)
    gr = cv2.cvtColor(res, cv2.COLOR_BGR2GRAY).astype(int)
    loc = cv2.blur(gr.astype(np.float32), (15, 15)); sat = res.max(2).astype(int) - res.min(2)
    lsat = cv2.blur(sat.astype(np.float32), (21, 21))
    band = (((np.abs(d) < 7) & (((gr < loc - 8) & (sat < 70)) | ((lsat > 35) & (sat < 90)))) | (np.abs(d) < 1.5)).astype(np.uint8)
    band = cv2.dilate(band, np.ones((3, 3), np.uint8)) * 255
    res = cv2.inpaint(res, band, 5, cv2.INPAINT_TELEA)
    top = res[max(0, T - 6):cy]
    full = np.vstack([top, cv2.rotate(top, cv2.ROTATE_180)])
    cx = (L + R) / 2
    full = full[:, int(cx - (R-L)/2) - 6:int(cx + (R-L)/2) + 6]
    cv2.imwrite(f'{WORK}/de_{n}.png', full)
