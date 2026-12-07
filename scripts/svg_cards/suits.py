"""Hand-drawn German suit symbols (Eichel, Schellen, Herz, Laub) as SVG."""
import sys, os
OUT = sys.argv[1]
INK = '#3b2412'
Y, YD = '#f6d417', '#c9a40c'
R, RD = '#dc2a1c', '#7c140e'
G, GD = '#22a046', '#0b5524'
BR = '#6b4423'

def svg(body, defs=''):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
            f'<defs>{defs}</defs>{body}</svg>\n')

RIGHT = '<clipPath id="r"><rect x="50" y="0" width="50" height="100"/></clipPath>'
def halves(path, light, dark_grad):
    return (f'<path d="{path}" fill="{light}"/>'
            f'<path d="{path}" fill="url(#{dark_grad})" clip-path="url(#r)"/>')

heart_p = ('M50 93C34 76 6 60 6 33C6 17 17 7 30 7C40 7 47 13 50 22'
           'C53 13 60 7 70 7C83 7 94 17 94 33C94 60 66 76 50 93Z')
heart = svg(
    halves(heart_p, R, 'hd') +
    f'<path d="{heart_p}" fill="none" stroke="{INK}" stroke-width="1.6" stroke-linejoin="round"/>',
    RIGHT + f'<linearGradient id="hd" x1="0" x2="1"><stop offset="0" stop-color="{RD}"/>'
    f'<stop offset="1" stop-color="#4e0a06"/></linearGradient>')

nut_p = 'M31 52V23C31 11 39 5 50 5C61 5 69 11 69 23V52Z'
cup_p = 'M14 63C14 53 30 47 50 47C70 47 86 53 86 63C86 77 70 85 50 85C30 85 14 77 14 63Z'
acorn = svg(
    f'<path d="M50 84C51 89 51 93 53 97" fill="none" stroke="{BR}" stroke-width="4" stroke-linecap="round"/>'
    f'<path d="M48 90C40 85 30 86 24 92C31 97 41 96 48 90Z" fill="{G}" stroke="{INK}" stroke-width="1.2"/>'
    + halves(nut_p, Y, 'nd') +
    f'<path d="M31 40H69V52H31Z" fill="{R}"/><path d="M50 40H69V52H50Z" fill="{RD}"/>'
    f'<path d="{nut_p}" fill="none" stroke="{INK}" stroke-width="1.6" stroke-linejoin="round"/>'
    + halves(cup_p, G, 'cd') +
    ''.join(f'<path d="M{18+i*2} {60+i*7}C30 {66+i*7} 70 {66+i*7} {82-i*2} {60+i*7}" fill="none" '
            f'stroke="{GD}" stroke-width="1.6" stroke-linecap="round"/>' for i in range(3)) +
    f'<path d="{cup_p}" fill="none" stroke="{INK}" stroke-width="1.6"/>',
    RIGHT +
    f'<linearGradient id="nd" x1="0" x2="1"><stop offset="0" stop-color="{RD}"/><stop offset="1" stop-color="#3e0c06"/></linearGradient>'
    f'<linearGradient id="cd" x1="0" x2="1"><stop offset="0" stop-color="{GD}"/><stop offset="1" stop-color="#05361a"/></linearGradient>')

bell = svg(
    f'<circle cx="50" cy="54" r="41" fill="url(#gold)"/>'
    f'<g clip-path="url(#ball)"><rect x="0" y="60" width="100" height="40" fill="{G}"/>'
    f'<rect x="50" y="60" width="50" height="40" fill="{GD}" opacity=".55"/>'
    f'<path d="M50 66V96M28 78H72" stroke="#062e14" stroke-width="3.5" stroke-linecap="round"/></g>'
    f'<circle cx="50" cy="78" r="4.5" fill="{Y}" stroke="{INK}" stroke-width="1.2"/>'
    f'<path d="M10 47Q50 40 90 47V61Q50 54 10 61Z" fill="{R}" stroke="{INK}" stroke-width="1.2"/>'
    f'<path d="M10 54Q50 47 90 54" fill="none" stroke="{RD}" stroke-width="2"/>'
    f'<ellipse cx="50" cy="20" rx="6" ry="7" fill="#2a1c0c"/>'
    f'<circle cx="50" cy="9" r="4" fill="none" stroke="{INK}" stroke-width="2.2"/>'
    f'<ellipse cx="36" cy="28" rx="9" ry="5" fill="#fff6b0" opacity=".7" transform="rotate(-30 36 28)"/>'
    f'<circle cx="50" cy="54" r="41" fill="none" stroke="{INK}" stroke-width="1.6"/>',
    '<clipPath id="ball"><circle cx="50" cy="54" r="41"/></clipPath>'
    f'<radialGradient id="gold" cx=".38" cy=".3" r=".75"><stop offset="0" stop-color="#fff07a"/>'
    f'<stop offset=".45" stop-color="{Y}"/><stop offset="1" stop-color="#8a6a06"/></radialGradient>')

leaf_p = ('M50 86C33 86 19 74 19 55C19 42 21 31 24 13Q28 18 31 22Q33 13 37 7Q40 14 44 19Q47 15 50 13'
          'Q53 15 56 19Q60 14 63 7Q67 13 69 22Q72 18 76 13C79 31 81 42 81 55C81 74 67 86 50 86Z')
veins = ''.join(
    f'<path d="M50 {y}Q{50-w*0.6} {y-3} {50-w} {y-9}" stroke="#c09c0a" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    f'<path d="M50 {y}Q{50+w*0.6} {y-3} {50+w} {y-9}" stroke="#0a4a20" stroke-width="1.6" fill="none" stroke-linecap="round"/>'
    for y, w in [(38, 20), (53, 25), (68, 24)])
leaf = svg(
    f'<path d="M50 83C50 90 46 94 40 98" fill="none" stroke="{BR}" stroke-width="4.5" stroke-linecap="round"/>'
    + halves(leaf_p, Y, 'ld') + veins +
    f'<path d="M50 16V84" stroke="{BR}" stroke-width="2.2"/>'
    f'<path d="{leaf_p}" fill="none" stroke="{INK}" stroke-width="1.6" stroke-linejoin="round"/>',
    RIGHT + f'<linearGradient id="ld" x1="0" x2="1"><stop offset="0" stop-color="{G}"/>'
    f'<stop offset="1" stop-color="{GD}"/></linearGradient>')

for name, s in dict(c=acorn, d=bell, h=heart, s=leaf).items():
    open(os.path.join(OUT, name + '.svg'), 'w').write(s)
