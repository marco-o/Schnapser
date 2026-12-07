import cv2, numpy as np, json, sys
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
G = json.load(open(WORK + '/geom.json'))
only = sys.argv[1:]
for n, g in G.items():
    if only and n not in only: continue
    if n[0] == 'A': continue
    img = cv2.imread(f'{WORK}/{n}.png'); H, W = img.shape[:2]
    L, R, yl, yr = g['L'], g['R'], g['yl'], g['yr']
    slope = (yr - yl) / (R - L)
    cx = g['cx']; cy = yl + slope * (cx - L)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = yy - (yl + slope * (xx - L))          # >0: below the diagonal
    rot = cv2.warpAffine(img, np.float32([[-1, 0, 2*cx], [0, -1, 2*cy]]), (W, H), flags=cv2.INTER_CUBIC)
    res = np.where((d < 0)[..., None], img, rot)
    dd = yy - (g['dyl'] + (g['dyr'] - g['dyl']) / (R - L) * (xx - L))   # the drawn line
    ddr = cv2.warpAffine(dd, np.float32([[-1, 0, 2*cx], [0, -1, 2*cy]]), (W, H))
    near = (np.abs(d) < 7) | ((d < 0) & (np.abs(dd) < 6)) | ((d >= 0) & (np.abs(ddr) < 6))
    gr = cv2.cvtColor(res, cv2.COLOR_BGR2GRAY).astype(int)
    loc = cv2.blur(gr.astype(np.float32), (15, 15))
    sat = res.max(2).astype(int) - res.min(2)
    lineish = (gr < loc - 8) & (sat < 70)
    lsat = cv2.blur(sat.astype(np.float32), (21, 21))
    band = ((near & lineish) | (near & (lsat > 35) & (sat < 90)) | (np.abs(d) < 1.5)).astype(np.uint8)
    band = cv2.dilate(band, np.ones((3, 3), np.uint8)) * 255
    res = cv2.inpaint(res, band, 5, cv2.INPAINT_TELEA)
    top = res[max(0, g['T'] - 6):int(round(cy))]
    full = np.vstack([top, cv2.rotate(top, cv2.ROTATE_180)])
    # crop to the frame, symmetric about cx
    x0 = int(round(cx - (R - L) / 2)) - 6; x1 = int(round(cx + (R - L) / 2)) + 6
    full = full[:, max(0, x0):x1]
    cv2.imwrite(f'{WORK}/de_{n}.png', full)
    print(n, full.shape, 'cy', round(cy, 1))
