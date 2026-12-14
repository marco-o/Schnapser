"""Where the suit signs sit on each card (top half, canonical 452 x 732 px;
the bottom half is the top turned 180 degrees). Each entry: suit, the box
it fills (x0, y0, x1, y1), rotation in degrees and whether the sign is
mirrored first. The signs themselves are client/public/suits/<suit>.svg."""

def column(suit, x0, x1, y0, y1, n, thick, rot=0, flip=False):
    if n == 1:
        cs = [(y0 + y1) / 2]
    else:
        cs = [y0 + thick / 2 + i * (y1 - y0 - thick) / (n - 1) for i in range(n)]
    return [(suit, x0, c - thick / 2, x1, c + thick / 2, rot, flip) for c in cs]

# the drawn part of each sign inside its 100 x 100 viewBox
BBOX = {'c': (13, 4, 87, 99), 'd': (8, 4, 92, 96), 'h': (5, 6, 95, 94), 's': (18, 6, 82, 100)}

TEN_W = 107   # the width of every sign on the tens (canonical px)

def tens(suit, cols):
    """The columns of a ten: every sign TEN_W wide (across the column),
    the first touching `top`, the last `bottom`, the rest evenly between."""
    bx0, by0, bx1, by1 = BBOX[suit]
    out = []
    for c in cols:
        cx, top, bottom, n = c[:4]
        rot, flip = (c[4], c[5]) if len(c) > 4 else (0, False)
        across, along = ((bx1 - bx0), (by1 - by0)) if rot % 180 == 0 else ((by1 - by0), (bx1 - bx0))
        thick = TEN_W * along / across
        out += column(suit, cx - TEN_W / 2, cx + TEN_W / 2, top, bottom, n, thick, rot, flip)
    return out

PIPS = {
    # courts: one sign in the corner
    'Kh': [('h', 38, 25, 150, 128, 0, False)],
    'Qh': [('h', 36, 25, 150, 128, 0, False)],
    'Jh': [('h', 32, 200, 150, 305, 0, False)],
    'Kd': [('d', 33, 22, 137, 140, 0, False)],
    'Qd': [('d', 40, 22, 146, 120, 0, False)],
    'Jd': [('d', 24, 212, 140, 332, 0, False)],
    'Ks': [('s', 34, 22, 132, 145, 0, False)],
    'Qs': [('s', 40, 20, 156, 152, 0, False)],
    'Js': [('s', 34, 218, 146, 348, 0, False)],
    'Kc': [('c', 33, 18, 132, 162, 0, False)],
    'Qc': [('c', 33, 18, 146, 166, 0, False)],
    'Jc': [('c', 28, 184, 142, 336, 0, False)],
    # aces: two signs, tilted outwards
    'Ah': [('h', 28, 25, 160, 140, -18, False), ('h', 290, 25, 422, 140, 18, False)],
    'Ad': [('d', 28, 22, 142, 152, -28, False), ('d', 293, 22, 412, 152, 28, False)],
    'As': [('s', 32, 22, 160, 162, -35, True), ('s', 290, 22, 420, 162, 35, False)],
    'Ac': [('c', 30, 22, 152, 152, -38, False), ('c', 298, 22, 420, 152, 38, False)],
    # tens: columns measured on the old pictures (client/public/cards/T*.webp):
    # (centre x, top, bottom, count). Every sign on every ten has the same
    # width, TEN_W, as printed.
    'Th': tens('h', [(90, 22, 320, 4), (360, 22, 320, 4), (225, 90, 252, 2)]),
    'Td': tens('d', [(91, 36, 324, 4), (358, 36, 324, 4), (226, 89, 256, 2)]),
    'Ts': tens('s', [(95, 30, 335, 5, -90, True), (357, 30, 335, 5, 90, False)]),
    'Tc': tens('c', [(95, 35, 338, 5, -90, True), (357, 35, 338, 5, 90, False)]),
}

TEN_SCALE = 1.0

def transform(suit, x0, y0, x1, y1, rot, flip, k=1.0, fill_width=False):
    """SVG transform placing the sign's drawn box on (x0, y0, x1, y1),
    scaled by k (canonical px to SVG units)."""
    bx0, by0, bx1, by1 = BBOX[suit]
    bw, bh = bx1 - bx0, by1 - by0
    cx, cy = (x0 + x1) / 2 * k, (y0 + y1) / 2 * k
    w, h = (x1 - x0) * k, (y1 - y0) * k
    if rot % 180:           # turned sideways: the sign's height runs across
        w, h = h, w
    # uniform: no stretching. Tens fill their column's width (the signs
    # overlap down the column, as printed); the others fit inside the box.
    if fill_width:   # tens: the column's width
        sx = sy = TEN_SCALE * ((x1 - x0) * k) / (bh if rot % 180 else bw)
    else:
        sx = sy = min(w / bw, h / bh)
    fx = -sx if flip else sx
    return (f'translate({cx:.2f} {cy:.2f}) rotate({rot}) scale({fx:.4f} {sy:.4f}) '
            f'translate({-(bx0 + bx1) / 2:.2f} {-(by0 + by1) / 2:.2f})')
