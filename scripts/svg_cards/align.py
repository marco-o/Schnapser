"""Aligns the photo rebuild (de_XX.png) onto the old small picture, both
at the canonical size, with an affine ECC fit. Writes al_XX.png and
old_XX.png (old picture upscaled)."""
import cv2, numpy as np, sys
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
PUB = os.path.join(HERE, '..', '..', 'client', 'public')
CW, CH = 452, 732
names = sys.argv[1:] or [c+s for s in 'hdsc' for c in 'ATKQJ']
for n in names:
    o = cv2.imread(f'{PUB}/cards/{n}.webp', cv2.IMREAD_UNCHANGED)
    a = o[..., 3:4].astype(np.float32) / 255
    o = (o[..., :3] * a + 255 * (1 - a)).astype(np.uint8)
    # old frame (1,1)-(88,146) -> canonical (6,6)-(446,726)
    sx, sy = 440 / 87, 720 / 145
    M = np.float32([[sx, 0, 6 - sx * 1 + (sx - 1) / 2], [0, sy, 6 - sy * 1 + (sy - 1) / 2]])
    old = cv2.warpAffine(cv2.resize(o, None, fx=1, fy=1), M, (CW, CH), flags=cv2.INTER_LANCZOS4,
                         borderValue=(255, 255, 255))
    de = cv2.resize(cv2.imread(f'{WORK}/de_{n}.png'), (CW, CH), interpolation=cv2.INTER_AREA)
    g1 = cv2.GaussianBlur(cv2.cvtColor(old, cv2.COLOR_BGR2GRAY), (0, 0), 3).astype(np.float32)
    g2 = cv2.GaussianBlur(cv2.cvtColor(de, cv2.COLOR_BGR2GRAY), (0, 0), 3).astype(np.float32)
    W = np.eye(2, 3, dtype=np.float32)
    try:
        cc, W = cv2.findTransformECC(g1, g2, W, cv2.MOTION_AFFINE,
                                     (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), None, 5)
    except cv2.error as e:
        cc = -1
    al = cv2.warpAffine(de, W, (CW, CH), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                        borderValue=(255, 255, 255))
    cv2.imwrite(f'{WORK}/old_{n}.png', old); cv2.imwrite(f'{WORK}/al_{n}.png', al)
    print(n, round(float(cc), 3), np.round(W, 3).tolist())
