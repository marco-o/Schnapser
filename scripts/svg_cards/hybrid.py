"""Hybrid raster per card: the old picture's shapes (upscaled) with the
photo's smooth colours. The photo is aligned onto the old picture
(affine, then dense optical flow); its low frequencies replace the old
picture's where the photo is genuine."""
import cv2, numpy as np, json, sys
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
CW, CH = 452, 732
SIG = float(sys.argv[1]) if len(sys.argv) > 1 else 4
names = sys.argv[2:] or [c+s for s in 'hdsc' for c in 'ATKQJ']
G = json.load(open(WORK + '/geom.json'))
dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
for n in names:
    old = cv2.imread(f'{WORK}/old_{n}.png').astype(np.float32)
    al = cv2.imread(f'{WORK}/al_{n}.png')
    g1 = cv2.GaussianBlur(cv2.cvtColor(old.astype(np.uint8), cv2.COLOR_BGR2GRAY), (0, 0), 2)
    g2 = cv2.GaussianBlur(cv2.cvtColor(al, cv2.COLOR_BGR2GRAY), (0, 0), 2)
    flow = dis.calc(g1, g2, None)
    flow = cv2.GaussianBlur(flow, (0, 0), 6)
    yy, xx = np.mgrid[0:CH, 0:CW].astype(np.float32)
    ph = cv2.remap(al, xx + flow[..., 0], yy + flow[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    # white-balance the photo on its paper
    gp = ph.mean(2); sp = ph.max(2) - ph.min(2)
    paper = (gp > np.percentile(gp, 60)) & (sp < 40)
    ph = np.clip(ph * (250.0 / np.percentile(ph[paper], 75, axis=0)), 0, 255)
    valid = np.ones((CH, CW), np.float32)
    if n[0] == 'A':
        # only the photo's own German part is genuine: the top half above
        # its diagonal, and that part turned 180 degrees
        g = G[n]; s = (g['yr'] - g['yl']) / (g['R'] - g['L'])
        # diagonal in canonical coords, approximately: through the right frame at
        # (g['yr']-g['T']+6) and the left frame at (g['yl']-g['T']+6), scaled to CH
        k = CH / (2 * 345 + 12)
        ylc, yrc = (g['yl'] - g['T'] + 6) * k, (g['yr'] - g['T'] + 6) * k
        d = yy - (ylc + (yrc - ylc) * (xx - 6) / (CW - 12))
        top = (d < -6) & (yy < CH / 2)
        valid = (top | top[::-1, ::-1]).astype(np.float32)
        valid = cv2.GaussianBlur(valid, (0, 0), 6)
    lo_o = cv2.GaussianBlur(old, (0, 0), SIG)
    lo_p = cv2.GaussianBlur(ph, (0, 0), SIG)
    # trust the photo only where it agrees with the old picture's colour
    # (a large difference means a misalignment, not a smoother gradient)
    diff = np.abs(lo_p - lo_o).max(2)
    agree = np.exp(-(diff / 45.0) ** 2)
    # and only on coloured areas: whites and greys stay as in the old picture
    so = lo_o.max(2) - lo_o.min(2)
    coloured = np.clip((so - 35) / 40, 0, 1)
    out = old + (lo_p - lo_o) * (valid * agree * coloured)[..., None]
    cv2.imwrite(f'{WORK}/hy_{n}.png', np.clip(out, 0, 255).astype(np.uint8))
