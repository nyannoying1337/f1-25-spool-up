"""Build the blue Pre-Start lamps in the game's own start lights. (The turbo gauge: build_gauge.py.)

usage: python build.py <addon folder> [work folder]

Stock inputs come from the launcher's baseline store (%LOCALAPPDATA%\\Swofty\\baseline); the race screens' own archives,
which the baseline lacks, are read from the game folder and must hold the same stock bytes. The Swofty repo's Python
tools (pkg, idf, uinode, uiops, gfx_material) are read from env SWOFTY_TOOLS.

What it writes (one overlay op for each archive in erp/spool_hud.json, the gauge's too):
- spool_hud.erp, into flow_race.erp and screens/race*.erp: race_main.idf with a group 'spool_prestart' beside the game's
  start lights (five unlit lamps from the game's own lamp art, five blue lit lamps), and race.ui with the nodes that
  show them from the DLL's leaves. Quads clone start_light.idf's 'bg' quad and bind its slot 'bg' to their own material.
"""
import hashlib
import json
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
sys.path.insert(0, HERE)
SWL = os.environ.get('SWOFTY_TOOLS')
if not SWL or not os.path.exists(os.path.join(SWL, 'idf.py')):
    raise SystemExit('set SWOFTY_TOOLS to the Swofty repo\'s tools folder (idf.py, pkg.py, uinode.py, uiops.py, gfx_material.py)')
sys.path.insert(0, SWL)

from compression import zstd  # noqa: E402
import bc7  # noqa: E402
import emb  # noqa: E402
import erpbuild as E  # noqa: E402
from erpmeta import index  # noqa: E402
import gfx_material as GM  # noqa: E402
import idf as I  # noqa: E402
import uinode as N  # noqa: E402
import uiops as U  # noqa: E402
from pkg import Arr, Obj, Pkg, Val  # noqa: E402
import sprites as SP  # noqa: E402

BUILD = '25251167-d873a1c8d204'
ERP = '2025_asset_groups/ui_package/flow_race.erp'
# Every archive that carries race_main.idf and race.ui: the screen archives hold the same stock bytes as flow_race
# (checked below while they are still stock), and the game may load the race screen from any of them.
ERPS = [ERP] + [f'2025_asset_groups/ui_package/screens/{n}.erp' for n in ('race', 'race_splitscreen', 'race_transition')]
GAME = r'F:\SteamLibrary\steamapps\common\F1 25'
P = 'eaid://ui_package/'
RACE_MAIN = P + 'art/osd/screens/race_main.idf'
RACE_UI = P + 'screens/race.ui'
LAMP_SCENE = P + 'art/osd/units/start_lights/start_light.idf'
LAMP_EMB = P + 'art/osd/units/start_lights/start_light.emb?context=default'
LAMP_MESH = LAMP_SCENE + '/bg?context=render'
LAMP_MODEL = LAMP_MESH + '?model'
BG_MAT = P + 'art/osd/materials/start_lights/start_light_bg.material'
BG_TEX = P + 'art/osd/textures/start_lights/start_light_bg.tif.image'
LIGHTS_TEX = P + 'art/texture_arrays/overrides.uidb/overrides.osd.start_lights.texarray.image'
TEX = P + 'art/osd/textures/spool_up/spool_{}.tif'
MAT = P + 'art/osd/materials/spool_up/spool_{}.material'
EMB = P + 'art/osd/components/spool_up/spool_{}.emb?context=default'
SLOT = 'bg'                 # start_light.idf's bg quad: its mesh's material slot
FMT_BC7_SRGB = 70
LIGHTS_Y = -3.39            # race_main.idf: anchor_top > start_lights
VM = '#view_model_data.hud_spool_'   # the core's hud.set takes only view_model_data.hud* leaves
UI = '2025_asset_groups/ui_package/'

GAUGE_ERPS = [UI + 'flow_race.erp', UI + 'flow_options.erp', UI + 'persistent.erp']
TEMPLATE_ERPS = [UI + 'flow_race.erp', UI + 'flow_options.erp']
LAYOUT_ERPS = [UI + 'persistent.erp']
LAMP_SPRITES = ('lamp',)
SLOT_OF = {'lamp': SLOT}

# The leaves (bool) the DLL writes and what each one shows. Keep in step with grid_start.cpp (NL_*).
LAMP_LEAVES = ['on', 'lamps', 'lit']


def stock_path(rel):
    base = os.path.join(os.environ['LOCALAPPDATA'], 'Swofty', 'baseline')
    d = json.load(open(os.path.join(base, BUILD, 'baseline.json')))
    sha = d['files'][rel]['sha256']
    p = os.path.join(base, 'objects', sha[:2], sha)
    assert hashlib.sha256(open(p, 'rb').read()).hexdigest() == sha, p
    return p


def read(archive, names):
    hdr, res = index(archive)
    doff = struct.unpack_from('<QQQ', hdr, 0x10)[2]
    want = {r[0]: r for r in res if r[0] in names}
    out = {}
    with open(archive, 'rb') as f:
        for n in names:
            if n not in want:
                raise KeyError(f'{archive}: no {n}')
            frs = []
            for fn, off, size, flags, comp, packed in want[n][3]:
                f.seek(doff + off)
                raw = f.read(packed)
                frs.append(zstd.decompress(raw) if comp == E.ZSTD else raw)
            out[n] = frs
    return out


# ---------------------------------------------------------------- resources
def surface(img):
    h, w = img.shape[:2]
    assert h % 4 == 0 and w % 4 == 0, (w, h)
    pix = bc7.encode(img)
    assert len(pix) == w * h
    back = bc7.decode6(pix, w, h)
    err = np.abs(back.astype(int) - img.astype(int)).mean()
    assert err < 4.0, ('bc7 error', err)
    return struct.pack('<10I', 2, 0x108, FMT_BC7_SRGB, w, h, 1, 1, 1, 0, 0), pix


def srv(tex):
    return struct.pack('<6I', 5, FMT_BC7_SRGB, 0, 1, 0, 0) + (tex + '.image').encode() + b'\0'


def material(stock_bytes, tex):
    m = GM.parse25(stock_bytes)
    seen = set()
    for p in m.params:
        if p.name in ('me_colour', 'me_finalColourTint'):
            p.value = struct.pack('<4f', 1, 1, 1, 1)
            seen.add(p.name)
        elif p.name == 'me_diffuseTexHeapIndex':
            p.link = tex
            seen.add(p.name)
        elif p.name == 'me_diffuseTex':
            p.value = tex
            seen.add(p.name)
    assert {'me_diffuseTex'} <= seen, seen
    out = GM.write25(m)
    back = GM.parse25(out)
    assert back.get('me_diffuseTex').value == tex
    return out


def sprite_resources(sprites, stock_material):
    res, embs = [], {}
    for name, s in sprites.items():
        tex, mat, eb = TEX.format(name), MAT.format(name), EMB.format(name)
        res.append((tex + '.image', 'GfxSurfaceRes', list(surface(s['img']))))
        res.append((tex, 'GfxSRVResource', [srv(tex)]))
        res.append((mat, 'GfxMaterialRes', [material(stock_material, tex)]))
        res.append((eb, 'GfxMatBindRes', [emb.write([(SLOT_OF[name], mat)])]))
        embs[name] = eb
    embs['stock_bg'] = LAMP_EMB
    return res, embs


# ---------------------------------------------------------------- scene
def _find(obj, name):
    if I._val(obj.get('name')) == name:
        return obj
    ch = obj.get('children')
    for c in (ch.items if isinstance(ch, Arr) else []):
        r = _find(c, name)
        if r is not None:
            return r
    return None


def _vec(v):
    return Val('vec3', [float(v[0]), float(v[1]), float(v[2]), 0.0])


def _param(o, name, value, vtype='stri'):
    for it in o['params'].items:
        if I._val(it.get('name')) == name:
            it.set('value', Val(it['value'].type, value))
            return
    I.set_param(o, name, value, vtype)


def _guid(name):
    import uuid
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'nick.grid-start-2026/' + name))


class Scene:
    def __init__(self, scene_bytes, path, quad_scene, quad_name, mesh, size):
        """scene_bytes: the scene to add to (its componentId must be path's); quads clone quad_name in quad_scene, whose
        mesh is a size x size quad in the x-z plane."""
        self.idf = I.Idf(scene_bytes)
        assert self.idf.scenes[0].name == I.component_id(path), path
        self.entry = self.idf.scenes[0].entry
        self.root = self.entry['scene']
        self.T_quad = _find(I.Idf(quad_scene).scenes[0].entry['scene'], quad_name)
        g = self.T_quad['geoms'].items[0]
        assert g['resourceid'].value == mesh, g['resourceid'].value
        lo, hi = I.get_param(self.T_quad, 'minExtents'), I.get_param(self.T_quad, 'maxExtents')
        self.mesh_w, self.mesh_h = hi[0] - lo[0], hi[2] - lo[2]
        assert abs(self.mesh_w - size) < 1e-4 and abs(self.mesh_h - size) < 1e-4, (lo, hi)
        self.names = set()

    def _base(self, name, pos, scale=(1, 1, 1)):
        assert name not in self.names, name
        self.names.add(name)
        o = I.clone_node(self.T_quad)
        o.set('name', Val('stri', name))
        _param(o, 'guid', _guid(name))
        o.set('position', _vec(pos))
        o.set('scale', _vec(scale))
        o.set('children', Arr([], o['children'].tag))
        o.set('anims', Arr([], o['anims'].tag))
        return o

    def null(self, name, pos, hidden=True):
        """A group: the quad with its geometry and extents taken away. Hidden in the scene: only the template's bound
        visible shows it, as the stock dial's speedo_number."""
        o = self._base(name, pos)
        o.set('rotation', Val('quat', [-0.0, -0.0, 0.0, -1.0]))
        o.set('geoms', Arr([], o['geoms'].tag))
        o['params'].items = [it for it in o['params'].items
                             if I._val(it.get('name')) not in ('minExtents', 'maxExtents', 'eLayer.layer', 'eLayer.layerIsOffset')]
        if hidden:
            _param(o, 'isHidden', True, 'bool')
        return o

    def quad(self, name, emb_path, pos, w, h, layer):
        """A w x h scene-unit quad centred on pos, showing the material emb_path binds to slot bg."""
        o = self._base(name, pos, (w / self.mesh_w, 1.0, h / self.mesh_h))
        o['geoms'].items[0].set('materialid', Val('stri', emb_path))
        _param(o, 'eLayer.layer', int(layer), 'si32')
        return o

    def to_bytes(self):
        return self.idf.to_bytes()


def _finish(B, stock_ids):
    ids = []
    for kid in B.root['children'].items:
        I.recompute_ids(kid, I._val(kid.get('name')), ids)
    I.relookup(B.entry)
    out = B.to_bytes()
    after = I.Idf(out)
    walked = {e.path: e.element_id for e, _ in after.scenes[0].root.walk()}
    changed = [k for k, v in stock_ids.items() if walked.get(k) != v]
    assert not changed, ('stock element ids changed', changed)
    assert len(set(ids)) == len(ids), 'elementId collision'
    names = [e.name for e, _ in after.scenes[0].root.walk()]
    assert len(names) == len(set(names)), 'element name used twice'
    return out


def build_scene(race_main, lamp_scene, sp, embs):
    """race_main.idf with the group spool_prestart (the lamps) under anchor_top -> (bytes, new elements)."""
    B = Scene(race_main, RACE_MAIN, lamp_scene, 'bg', LAMP_MESH, 0.72)
    anchor = _find(B.root, 'anchor_top')
    lights = _find(anchor, 'start_lights')
    assert anchor is not None and lights is not None
    assert abs(lights['position'].value[1] - LIGHTS_Y) < 1e-4, lights['position'].value
    assert _find(B.root, 'spool_prestart') is None, 'race_main.idf already has spool_prestart'
    stock_ids = {e.path: e.element_id for e, _ in B.idf.scenes[0].root.walk()}

    def su(px_x, px_y):   # px from the lamp row's centre, y down -> scene units, y up
        return (px_x / 100.0, -px_y / 100.0, 0.0)

    top = B.null('spool_prestart', (0.0, LIGHTS_Y, 0.0))
    lamps = B.null('spool_lamps', (0, 0, 0))
    lit = B.null('spool_lamps_lit', (0, 0, 0))
    for name, spr, cx, cy, w, h, layer in SP.layout(sp):
        if name.startswith('spool_lamp_bg'):
            lamps['children'].items.append(B.quad(name, embs[spr], su(cx, cy), w / 100.0, h / 100.0, layer))
        elif name.startswith('spool_lamp_on'):
            lit['children'].items.append(B.quad(name, embs[spr], su(cx, cy), w / 100.0, h / 100.0, layer))
    lamps['children'].items.append(lit)
    top['children'].items.append(lamps)
    anchor['children'].items.append(top)
    return _finish(B, stock_ids), len(B.names)


# ---------------------------------------------------------------- template
def _bool_prop(default, db):
    return U.obj(('value', Val('bool', bool(default))), ('dbentry', U.S(db)))


def _grp(name, leaf, element, kids=()):
    return U.node(name, 'UIGP', [('visible', _bool_prop(False, VM + leaf))], kids=list(kids), layout=[element],
                  behav=U.GROUP_BEHAVIOURS)


def _bound(root):
    """The leaves the nodes under root bind their visible to."""
    bound = []

    def walk(x):
        if N.is_node(x):
            v = x.items[N.PROPS].get('visible')
            if isinstance(v, Obj) and v.get('dbentry') is not None and v['dbentry'].value.startswith(VM):
                bound.append(v['dbentry'].value[len(VM):])
            for c in N.children(x):
                walk(c)
        elif isinstance(x, Arr):
            for c in x.items:
                walk(c)
        elif isinstance(x, Obj):
            for _k, v in x.items:
                walk(v)
    walk(root)
    return bound


def build_ui(ui_bytes):
    """race.ui with the group spool_prestart on the race screen (main_start_lights' sibling)."""
    p = Pkg(ui_bytes)
    race = p.root['Screens'].items[0]
    assert N.name(race) == 'race'
    names = [N.name(c) for c in N.children(race)]
    assert 'main_start_lights' in names and 'spool_prestart' not in names, names
    msl = N.child(race, 'main_start_lights')
    lay = msl.items[N.LAYOUT].items[0].items
    assert [b['debugName'].value for b in lay] == ['in_race_screen', 'start_lights'], 'start lights moved'

    lamps = _grp('lamps', 'lamps', 'spool_lamps', [_grp('lit', 'lit', 'spool_lamps_lit')])
    top = U.node('spool_prestart', 'UIGP', [('visible', _bool_prop(False, VM + 'on'))], kids=[lamps],
                 behav=U.GROUP_BEHAVIOURS)
    top.items[N.LAYOUT] = U.layout_path('in_race_screen', 'spool_prestart')
    N.fix_ids(top, 'race')
    # after main_start_lights, so it draws in the same order relative to the rest of the screen
    kids = race.items[N.CHILDREN].items
    kids.insert(kids.index(msl) + 1, top)
    out = p.to_bytes()
    # read back: every leaf bound once, the stock nodes unchanged
    back = Pkg(out)
    assert sorted(_bound(back.root)) == sorted(LAMP_LEAVES), sorted(_bound(back.root))
    stock = Pkg(ui_bytes)
    s_race = stock.root['Screens'].items[0]
    b_race = back.root['Screens'].items[0]
    s_kids = [c for c in N.children(s_race)]
    b_kids = [c for c in N.children(b_race) if N.name(c) != 'spool_prestart']
    assert len(s_kids) == len(b_kids)
    for a, b in zip(s_kids, b_kids):
        assert Pkg.__name__ and N.name(a) == N.name(b)
    for scr_s, scr_b in zip(stock.root['Screens'].items[1:], back.root['Screens'].items[1:]):
        assert N.name(scr_s) == N.name(scr_b)
    return out


def _same_in(archives, names, ref):
    """Assert the archives hold the same bytes as ref for names: baseline archives from the store, the rest from the game
    folder while Swofty has not built them yet (the store only keeps the archives it has rewritten before)."""
    base = json.load(open(os.path.join(os.environ['LOCALAPPDATA'], 'Swofty', 'baseline', BUILD, 'baseline.json')))['files']
    game = os.environ.get('F1_25_DIR', GAME)
    for rel in archives:
        if rel in base:
            path = stock_path(rel)
        else:
            path = os.path.join(game, rel)
            if not os.path.exists(path):
                raise SystemExit(f'{path} is missing: set F1_25_DIR to the game folder')
            if any('/spool_up/' in r[0] for r in index(path)[1]):
                print(f'{rel}: already built with this addon, not compared')
                continue
        o = read(path, names)
        for n in names:
            assert o[n] == ref[n], f'{rel} carries a different {n}'


def write_erp(addon, name, ref_erp, resources):
    """resources: [(name, type, fragments, like)] -> erp/<name>.erp, read back."""
    a = E.Archive(ref_erp)
    for n, t, fr, like in resources:
        a.add(n, t, fr, like)
    path = os.path.join(addon, 'erp', name + '.erp')
    size = a.write(path)
    back = E.read_all(path)
    assert len(back) == len(resources)
    for n, t, fr, like in resources:
        assert back[n][1] == list(fr), n
    return size


def main():
    addon = sys.argv[1]
    work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, 'work')
    os.makedirs(work, exist_ok=True)
    os.makedirs(os.path.join(addon, 'erp'), exist_ok=True)
    race = stock_path(ERP)
    st = read(race, [RACE_MAIN, RACE_UI, LAMP_SCENE, BG_MAT, BG_TEX, LIGHTS_TEX, LAMP_MODEL, LAMP_EMB,
                     ])
    assert b'\0bg\0' in b''.join(st[LAMP_MODEL]), 'start_light bg mesh slot'
    head = struct.unpack('<10I', st[LIGHTS_TEX][0])
    assert head[2:5] == (FMT_BC7_SRGB, 128, 128) and head[7] == 2, head
    red = bc7.decode(st[LIGHTS_TEX][1][16384:32768], 128, 128)   # layer 1: the lit red lamp (set_red)
    assert red[..., 0].astype(int).sum() > 3 * red[..., 1].astype(int).sum(), 'layer 1 is not the red lamp'
    _same_in(ERPS[1:], [RACE_MAIN, RACE_UI, LAMP_SCENE, LAMP_MODEL, LAMP_EMB, BG_MAT], st)

    sp = {k: v for k, v in SP.sprites(red).items() if k in LAMP_SPRITES}
    res, embs = sprite_resources(sp, st[BG_MAT][0])
    scene, n_lamps = build_scene(st[RACE_MAIN][0], st[LAMP_SCENE][0], sp, embs)
    ui = build_ui(st[RACE_UI][0])

    sizes = {
        'spool_hud': write_erp(addon, 'spool_hud', race, [(RACE_MAIN, 'UILayout', [scene], None),
                                                          (RACE_UI, 'UIDF', [ui], None)] +
                               [(n, t, fr, None) for n, t, fr in res]),
    }
    ops = {'schema_version': 1, 'ops': [
        {'op': 'overlay', 'erps': ERPS, 'source': 'erp/spool_hud.erp'},
        {'op': 'overlay', 'erps': GAUGE_ERPS, 'source': 'erp/spool_gauge.erp'},
        {'op': 'overlay', 'erps': TEMPLATE_ERPS, 'source': 'erp/spool_template.erp'},
        {'op': 'overlay', 'erps': LAYOUT_ERPS, 'source': 'erp/spool_layout.erp'},
    ]}
    with open(os.path.join(addon, 'erp', 'spool_hud.json'), 'w', newline='\n') as f:
        json.dump(ops, f, indent=2)
        f.write('\n')
    for nm, b in (('race_main.idf', scene), ('race.ui', ui)):
        open(os.path.join(work, nm), 'wb').write(b)
    print(f'race_main.idf {len(st[RACE_MAIN][0])} -> {len(scene)} bytes, {n_lamps} new elements; '
          f'race.ui {len(st[RACE_UI][0])} -> {len(ui)} bytes')
    print(f'{len(LAMP_LEAVES)} leaves bound; erp sizes {sizes}')


if __name__ == '__main__':
    main()
