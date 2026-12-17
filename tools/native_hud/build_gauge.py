"""Build Spool Up's turbo gauge: an element of the game's own HUD with its own entry in the HUD editor.

usage: python build_gauge.py <addon folder> [preview folder]
Needs Python 3.14, numpy, Pillow and rsvg-convert. Reads the game's archives from F1_25_DIR (default: the Steam folder).

Writes erp/spool_gauge.erp, spool_template.erp and spool_layout.erp (build.py writes spool_hud.erp, the blue lamps).

Two looks in one scene, switched by a leaf: 'game' (the frame of the game's own prompts, 14 slanted slashes that turn
green) and 'halo' (Project Halo's glass capsule, 7 pairs of arcs that light from the middle outwards). The DLL writes the
leaves (view_model_data.hud_spool_*, grid_start.cpp NL_*); gauge_leaves.txt lists them.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
import hudkit as H  # noqa: E402

KEY, TMPL = 'spool_gauge', 'hud_spool_gauge'
SCENE = H.P + 'art/osd/components/spool_up/spool_gauge.idf'
TEMPL = H.P + 'templates/spool_up_templates.ui'
L = 'hud_spool_'
Y0 = 443                    # the gauge's middle, from the top: under the start lights
SLATS, PAIRS = 14, 7
PREVIEW = 9                 # slats lit in the editor's picture
GREEN, MINT, BLUE = '#5fe36a', '#18d6a0', '#3fb2ff'
PITCH, SLANT, SLAT_W, SLAT_H = 16.5, 10, 9.5, 23     # the slashes
ROW_X = -(SLATS * PITCH - 5) / 2 - 5


def slash(x, y, c, a=1):
    return (f'<path d="M{x} {y + SLAT_H}L{x + SLANT} {y}h{SLAT_W}L{x + SLAT_W} {y + SLAT_H}Z" fill="{c}" opacity="{a}"/>')


def game_frame(full):
    """400 x 64, the middle at (200, 32)"""
    c = GREEN if full else '#fff'
    d = ('<linearGradient id="t"><stop offset="0" stop-color="#14151a" stop-opacity="0"/><stop offset=".25" stop-color="#14151a" '
         'stop-opacity=".82"/><stop offset=".75" stop-color="#14151a" stop-opacity=".82"/><stop offset="1" stop-color="#14151a" '
         'stop-opacity="0"/></linearGradient><linearGradient id="l" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="400" y2="0">'
         + ''.join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, a in ((0, 0), (.4, .95), (.6, .95), (1, 0)))
         + '</linearGradient>')
    b = ('<rect y="13" width="400" height="50" fill="url(#t)"/><path d="M126 13L136 1H264L274 13Z" fill="#14151a" opacity=".82"/>'
         '<path d="M0 13H126L136 1H264L274 13H400M0 63H400" fill="none" stroke="url(#l)" stroke-width="1.6"/>')
    b += ''.join(slash(200 + ROW_X + i * PITCH, 31, c, 1 if full else .2) for i in range(SLATS))
    return H.svg(b, 400, 64, d)


def game_slat():
    return H.svg(slash(.25, .5, '#fff'), 20, 24)


def arc(i, cx, cy, side):
    x, h, bow = cx + side * (60 + i * 11.2), 15 - i * .9, side * (3 + i * .5)
    return f'M{x - bow * .5:.2f} {cy - h:.2f}Q{x + bow * 1.5:.2f} {cy} {x - bow * .5:.2f} {cy + h:.2f}'


GLOW = '<filter id="f" x="-200%" y="-50%" width="500%" height="200%"><feGaussianBlur stdDeviation="3"/></filter>'


def lit(d, c):
    return (f'<path d="{d}" fill="none" stroke="{c}" stroke-width="6" opacity=".45" filter="url(#f)"/>'
            f'<path d="{d}" fill="none" stroke="{c}" stroke-width="4.2" stroke-linecap="round"/>')


def halo_capsule(full):
    """320 x 76, the middle at (160, 38)"""
    cx, cy, hw = 160, 38, 150
    p = ('#5ff0c4', 1, MINT, 1) if full else ('#8fa0ac', .34, '#5b6d7a', .34)
    d = ('<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3f5a6b" stop-opacity=".86"/><stop '
         'offset=".5" stop-color="#1b2f3f" stop-opacity=".9"/><stop offset="1" stop-color="#0c1a27" stop-opacity=".92"/>'
         f'</linearGradient><linearGradient id="p" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p[0]}" '
         f'stop-opacity="{p[1]}"/><stop offset="1" stop-color="{p[2]}" stop-opacity="{p[3]}"/></linearGradient>' + GLOW)
    b = (f'<path d="M{cx - hw} {cy}Q{cx - hw + 6} {cy - 25} {cx - hw + 38} {cy - 26}Q{cx} {cy - 31} {cx + hw - 38} {cy - 26}Q'
         f'{cx + hw - 6} {cy - 25} {cx + hw} {cy}Q{cx + hw - 6} {cy + 25} {cx + hw - 38} {cy + 26}Q{cx} {cy + 31} {cx - hw + 38} '
         f'{cy + 26}Q{cx - hw + 6} {cy + 25} {cx - hw} {cy}Z" fill="url(#g)" stroke="#96d4de" stroke-opacity=".55" '
         'stroke-width="1.3"/>')
    for side in (-1, 1):
        for i in range(PAIRS):
            a = arc(i, cx, cy, side)
            b += lit(a, MINT) if full else (f'<path d="{a}" fill="none" stroke="#93a9bb" stroke-width="2.2" opacity=".45" '
                                            'stroke-linecap="round"/>')
    pill = f'x="{cx - 47}" y="{cy - 13}" width="94" height="26" rx="13"'
    b += f'<rect {pill} fill="{MINT}" opacity=".7" filter="url(#f)"/>' if full else ''
    b += (f'<rect {pill} fill="url(#p)" stroke="{"#8cf0d0" if full else "#93a9bb"}" stroke-opacity=".8" stroke-width="1.1"/>')
    return H.svg(b, 320, 76, d)


def halo_arc(i, side):
    """28 x 48 around the arc's own place"""
    return H.svg(lit(arc(i, 14 - side * (60 + i * 11.2), 24, side), BLUE), 28, 48, GLOW)


def art():
    s = {'frame': game_frame(False), 'frame_full': game_frame(True), 'slash': game_slat(),
         'capsule': halo_capsule(False), 'capsule_full': halo_capsule(True)}
    return s | {f'arc{"lr"[side > 0]}{i}': halo_arc(i, side) for i in range(PAIRS) for side in (-1, 1)}


def build(geom, emb):
    s = H.Scene(SCENE, 'nick.grid-start-2026')
    s.geom = geom
    leaves = set()

    def group(parent, name, leaf, preview=False, kids=()):
        leaves.add(leaf)
        return s.null(parent, name, hidden=not preview), H.show(L + leaf, name, *kids)

    def words(parent, name, mid, cap, text, colour):
        s.text(parent, name, 0, mid, cap, 'OSD_17_bold', 'centre', 200)
        return [H.words(name, text), H.colour(name, colour)]

    s.point('tl_customisation', -200, -34)
    s.point('br_customisation', 200, 34)
    root, tree = group(None, 'spool_gauge', 'gauge', True)
    kids = tree[1].items

    g, n = group(root, 'sg_game', 'game', True)
    q, m = group(g, 'sg_idle', 'idle', True)
    s.quad(q, 'sg_frame', emb['frame'], -200, -32, 400, 64, 35)
    m[1].items += words(q, 'sg_title', -18 + 1.5, 9.3, 'TURBO', '#ffffff')
    for i in range(SLATS):
        o, k = group(q, f'sg_s{i + 1:02d}', f's{i + 1:02d}', i < PREVIEW)
        s.quad(o, f'sg_slash{i + 1:02d}', emb['slash'], ROW_X + i * PITCH - .25, -1.5, 20, 24, 37)
        m[1].items.append(k)
    q, f = group(g, 'sg_full', 'full')
    s.quad(q, 'sg_frame_full', emb['frame_full'], -200, -32, 400, 64, 36)
    f[1].items += words(q, 'sg_title_full', -18 + 1.5, 9.3, 'TURBO READY', GREEN)
    n[1].items += [m, f]
    kids.append(n)

    g, n = group(root, 'sh_halo', 'halo')
    q, m = group(g, 'sh_idle', 'idle')
    s.quad(q, 'sh_capsule', emb['capsule'], -160, -38, 320, 76, 35)
    m[1].items += words(q, 'sh_title', .3, 10.4, 'TURBO', '#e4f0f3')
    for i in range(PAIRS):
        o, k = group(q, f'sh_p{i + 1}', f's{2 * i + 1:02d}')          # a pair lights with every second slat
        for side in (-1, 1):
            s.quad(o, f'sh_arc{"lr"[side > 0]}{i + 1}', emb[f'arc{"lr"[side > 0]}{i}'], side * (60 + i * 11.2) - 14, -24, 28, 48, 37)
        m[1].items.append(k)
    q, f = group(g, 'sh_full', 'full')
    s.quad(q, 'sh_capsule_full', emb['capsule_full'], -160, -38, 320, 76, 36)
    f[1].items += words(q, 'sh_title_full', .3, 10.4, 'FULL', '#04241b')
    n[1].items += [m, f]
    kids.append(n)
    return s, tree, leaves


def state(look, level):
    full = level >= SLATS
    v = {'gauge': True, look: True, 'full': full, 'idle': not full}
    v |= {f's{i:02d}': not full and i <= level for i in range(1, SLATS + 1)}
    return {'view_model_data.' + L + k: x for k, x in v.items()}


def previews(folder, scene, tpl, images):
    from PIL import Image
    from simulate import simulate
    os.makedirs(folder, exist_ok=True)
    frame = os.environ.get('HUD_FRAME')
    bg = Image.open(frame).crop([round(v * 4 / 3) for v in (740, 390, 1180, 496)]) if frame else None
    t = [simulate(scene, tpl, images, state(look, lv), (440, 106), (220, 53), os.path.join(HERE, 'saira.ttf'), bg=bg)
         for look in ('game', 'halo') for lv in (0, 8, 14)]
    w, h = t[0].size
    sheet = Image.new('RGB', (3 * (w + 8), 2 * (h + 8)))
    for i, im in enumerate(t):
        sheet.paste(im.convert('RGB'), (i % 3 * (w + 8), i // 3 * (h + 8)))
    sheet.save(os.path.join(folder, 'turbo.png'))


def main():
    addon = sys.argv[1]
    race, pers = H.UI + 'flow_race.erp', H.UI + 'persistent.erp'
    st = H.read(race, [H.WW_SCENE, H.TEMPLATES])
    st.update(H.read(pers, [H.LAYOUTS]))
    emb, res, images = {}, [], art()
    for name, img in images.items():
        emb[name], r = H.sprite_resources('spool_up', 'spool_' + name, img)
        res += r
    s, tree, leaves = build(H.wrong_way_geom(st[H.WW_SCENE][0]), emb)
    assert leaves == {'gauge', 'idle', 'full', 'game', 'halo'} | {f's{i:02d}' for i in range(1, SLATS + 1)}
    scene = s.to_bytes(st[H.WW_SCENE][0])
    tpl = H.template(st[H.TEMPLATES][0], TMPL, SCENE, KEY, [tree], look_back='turbo')
    lay = H.layout(st[H.LAYOUTS][0], KEY, TMPL, SCENE, 'anchor_top', 0, Y0)
    for name, ref, r in (('spool_gauge', race, [(SCENE, 'UILayout', [scene], H.WW_SCENE)] + [(n, t, f, None) for n, t, f in res]),
                         ('spool_template', race, [(TEMPL, 'UIDF', [tpl], H.TEMPLATES)]),
                         ('spool_layout', pers, [(H.LAYOUTS, 'UIDL', [lay], None)])):
        print(f'{name}.erp: {len(r)} resources, {H.write_erp(os.path.join(addon, "erp", name + ".erp"), ref, r)} bytes')
    with open(os.path.join(HERE, 'gauge_leaves.txt'), 'w', newline='\n') as f:
        f.writelines(f'{L}{n}\n' for n in sorted(leaves))
    print(f'{len(s.names)} elements, {len(leaves)} leaves')
    if len(sys.argv) > 2:
        previews(sys.argv[2], scene, tpl, {emb[n]: i for n, i in images.items()})


if __name__ == '__main__':
    main()
