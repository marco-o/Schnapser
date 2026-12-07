"""Cuts the 20 cards out of the photo and straightens each one."""
import cv2, numpy as np, json
im = cv2.imread('/tmp/src/sheet.jpg')
cards = json.load(open('/tmp/src/cards.json'))
ROWS, COLS = 'hdsc', 'ATKQJ'
OW, OH = 480, 740
for i, d in enumerate(cards):
    q = np.array(d['q'], np.float32)
    s = q.sum(1); df = np.diff(q, axis=1).ravel()
    tl, br = q[s.argmin()], q[s.argmax()]
    tr, bl = q[df.argmin()], q[df.argmax()]
    M = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl]), np.float32([[0,0],[OW,0],[OW,OH],[0,OH]]))
    out = cv2.warpPerspective(im, M, (OW, OH), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    name = COLS[i % 5] + ROWS[i // 5]
    cv2.imwrite(f'/tmp/src/{name}.png', out)
