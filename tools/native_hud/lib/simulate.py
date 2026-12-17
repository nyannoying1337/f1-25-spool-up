"""Draw a built HUD element as the game would, from the finished scene and template bytes and a set of leaves: checks the
bindings, the places and the draw order without the game. Text is drawn in Saira, not in the game's font."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pkg import Pkg


def nodes(n):
    yield n
    for c in n[1]:
        yield from nodes(c)


def simulate(scene, tpl, images, leaves, size, origin, font, k=4 / 3, bg=None):
    """images: emb path -> RGBA array. origin: the element's origin in px (1080p). leaves: path -> value."""
    vis, text, col = {}, {}, {}
    for t in Pkg(tpl).root['Templates']:
        for n in nodes(t):
            p = n[0]
            el = n[4][0][0]['debugName'].value if len(n[4]) else None
            if el is None:
                continue
            if 'visible' in p:
                v = p['visible']
                vis[el] = leaves.get(v['dbentry'].value[1:], v['value'].value) if 'dbentry' in v else v['value'].value
            if 'text' in p:
                v = p['text']
                text[el] = leaves.get(v['dbentry'].value[1:], '') if 'dbentry' in v else v['value'].value
            if 'colourOverride' in p:
                col[el] = tuple(p['colourOverride']['value'].value)
    draw = []

    def walk(o, x, y, s):
        nm = o['name'].value
        if not vis.get(nm, True):
            return
        px, py = o['position'].value[:2]
        x, y = x + px * 100 * s, y - py * 100 * s
        ps = {i['name'].value: i['value'].value for i in o['params']}
        if len(o['geoms']):
            w, h = o['scale'].value[0] * 100 * s, o['scale'].value[2] * 100 * s
            draw.append((ps['eLayer.layer'], len(draw), 'q', o['geoms'][0]['materialid'].value, x, y, w, h))
            return
        if o['typeName'].value.startswith(b'eText'):
            draw.append((ps['eLayer.layer'], len(draw), 't', nm, x, y, s, ps))
            return
        for c in o['children']:
            walk(c, x, y, s * o['scale'].value[0])
    walk(Pkg(scene).root['scenelist'][0]['scene'], *origin, 1)
    im = bg.convert('RGBA') if bg else Image.new('RGBA', (round(size[0] * k), round(size[1] * k)), (70, 84, 98, 255))
    for d in sorted(draw, key=lambda d: d[:2]):
        if d[2] == 'q':
            _, _, _, eb, x, y, w, h = d
            x0, y0, x1, y1 = round((x - w / 2) * k), round((y - h / 2) * k), round((x + w / 2) * k), round((y + h / 2) * k)
            q = Image.fromarray(images[eb], 'RGBA').resize((max(1, x1 - x0), max(1, y1 - y0)), Image.BILINEAR)
            lay = Image.new('RGBA', im.size)
            lay.paste(q, (x0, y0))
            im = Image.alpha_composite(im, lay)
        else:
            _, _, _, nm, x, y, s, ps = d
            em = int(ps['style'].split('_')[-2]) * s * k
            f = ImageFont.truetype(font, 1000)
            f = ImageFont.truetype(font, max(1, round(em * 0.672 / 0.688)))
            f.set_variation_by_axes([700 if 'bold' in ps['style'] else 500, 125])
            t = text.get(nm, '').upper()
            w = f.getlength(t)
            assert w <= ps['boxWidth'] * 100 * s * k, (nm, t, 'wider than its box')
            ax = {'left': 0, 'centre': w / 2, 'right': w}[ps['halign']]
            lay = Image.new('RGBA', im.size)
            ImageDraw.Draw(lay).text((x * k - ax, y * k), t, font=f, fill=col.get(nm, (255, 255, 255, 255)), anchor='ls')
            im = Image.alpha_composite(im, lay)
    return im
