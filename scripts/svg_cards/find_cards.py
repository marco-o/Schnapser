import cv2, numpy as np, json
import os
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK', '/tmp/svgcards')  # intermediate pictures
im = cv2.imread(WORK + '/sheet.jpg')
g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
_, m = cv2.threshold(g, 120, 255, cv2.THRESH_BINARY)
m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7,7),np.uint8))
cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
cards = []
for c in cs:
    a = cv2.contourArea(c)
    if a < 50000: continue
    hull = cv2.convexHull(c)
    peri = cv2.arcLength(hull, True)
    q = cv2.approxPolyDP(hull, 0.02*peri, True)
    x,y,w,h = cv2.boundingRect(c)
    cards.append(dict(a=a, x=x, y=y, w=w, h=h, n=len(q), q=q.reshape(-1,2).tolist()))
cards.sort(key=lambda d: (round(d['y']/300), d['x']))
for d in cards: print(d['x'], d['y'], d['w'], d['h'], d['n'], int(d['a']))
json.dump(cards, open(WORK + '/cards.json','w'))
