"""Cuts the 20 cards out of the photo and straightens each one."""
import cv2, numpy as np, json
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
im = cv2.imread(WORK + '/sheet.jpg')
cards = json.load(open(WORK + '/cards.json'))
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
    cv2.imwrite(f'{WORK}/{name}.png', out)
