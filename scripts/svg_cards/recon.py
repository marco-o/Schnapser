"""Rebuilds the German (top) half of each card from the photo: the part
above the diagonal is taken as is, the wedge below it from the same card
turned 180 degrees (the courts and tens are double-ended)."""
import cv2, numpy as np, json, sys, os
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
ROUGH = {  # card: (yL at left frame, yR at right frame, midline y)
    **{k: (540, 195, 362) for k in 'Kh Qh Jh Kd Qd Jd Ks Qs Js Kc Qc Jc'.split()},
    'Th': (560, 190, 380), 'Td': (545, 190, 358), 'Ts': (555, 195, 375), 'Tc': (540, 195, 355),
    'Ah': (540, 190, None), 'Ad': (540, 190, None), 'As': (540, 190, None), 'Ac': (540, 190, None),
}
only = sys.argv[1:]

def linemask(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(int)
    paper = cv2.medianBlur(g.astype(np.uint8), 31).astype(int)
    return (((paper - g) > 20) & (hsv[..., 1] < 100)).astype(np.float32)

out = {}
for n, (yl0, yr0, my0) in ROUGH.items():
    if only and n not in only: continue
    img = cv2.imread(f'{WORK}/{n}.png'); H, W = img.shape[:2]
    m = linemask(img)
    colp = m[60:180].mean(0)
    L = 3 + int(np.argmax(colp[3:70])); R = W - 70 + int(np.argmax(colp[W-70:W-3]))
    rowp = m[:, 140:340].mean(1); T = 3 + int(np.argmax(rowp[3:45]))
    xs = np.arange(L+6, R-6).astype(np.float32)
    best = (-1, 0, 0)
    for yl in range(yl0-35, yl0+36):
        for yr in range(yr0-35, yr0+36):
            ys = yl + (yr-yl) * (xs-L) / (R-L)
            sc = m[np.clip(np.round(ys).astype(int), 0, H-1), xs.astype(int)].mean()
            if sc > best[0]: best = (sc, yl, yr)
    _, yl, yr = best
    slope = (yr-yl) / (R-L)
    diag_y = lambda x: yl + slope * (x - L)
    my = None
    if my0:
        bestm = (-1, 0)
        for y in range(my0-25, my0+26):
            x_end = L + (y - yl) / slope  # where the midline meets the diagonal
            seg = m[y, L+6:int(x_end)-6]
            if len(seg) > 30 and seg.mean() > bestm[0]: bestm = (seg.mean(), y)
        my = bestm[1]
        cx = L + (my - yl) / slope
    else:
        cx = (L+R)/2
    out[n] = dict(L=L, R=R, T=T, yl=yl, yr=yr, my=my, cx=float(cx), score=round(float(best[0]), 3))
    print(n, out[n], 'frame centre', (L+R)/2)
json.dump(out, open(WORK + '/geom.json', 'w'), indent=1)
