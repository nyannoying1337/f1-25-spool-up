"""Build a game HUD element without the Swofty repository's tools: a scene (.idf), its template (.ui), its entry in the
HUD editor (hud_layouts.uidl) and its sprites, as ready overlay archives.

Lengths are px at 1920 x 1080, y down, from the element's origin; 100 px = 1 scene unit.
Ids (checked against the game's own files): an element's id is djb2 of its dotted path under Scene Root, a template
node's id djb2 of its dotted path, a scene's component id the first 8 bytes (big endian) of md5(path without .idf).
"""
import copy
import hashlib
import io
import os
import struct
import subprocess
import uuid

import numpy as np
from PIL import Image

import bc7
import emb
import erpbuild as E
from pkg import Arr, Obj, Pkg, Val, aligned, same

P = 'eaid://ui_package/'
UI = '2025_asset_groups/ui_package/'
LAYOUTS = P + 'art/osd/screens/hud_layouts/hud_layouts.uidl'
WW_SCENE = P + 'art/osd/components/indicators/indicator_wrong_way.idf'   # its 1 x 1 quad is every sprite's mesh
TEMPLATES = P + 'templates/hud_dynamic_templates.ui'
TEX = 2                                   # texels per px
CAP_EM = 0.672                            # the game font's cap height / em (measured in game by Project Halo)
SRGB7 = 70


def djb2(s):
    h = 5381
    for c in s.encode():
        h = (h * 33 + c) & 0xffffffff
    return h


def component_id(path):
    return int.from_bytes(hashlib.md5(path.removesuffix('.idf').encode()).digest()[:8], 'big')


def S(v):
    return Val('stri', v)


def obj(**kw):
    return Obj(kw.items())


def param(value, name):
    return Obj([('value', value), ('name', S(name))])


# ---------------------------------------------------------------- sprites
def svg(body, w, h, defs=''):
    """An SVG drawing of w x h px -> straight-alpha RGBA at TEX texels per px, the edge colour bled into the clear pixels
    (the game filters between texels: black behind the edge would show as a dark fringe)."""
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w * TEX}" height="{h * TEX}" viewBox="0 0 {w} {h}">'
         f'<defs>{defs}</defs>{body}</svg>')
    png = subprocess.run(['rsvg-convert'], input=s.encode(), stdout=subprocess.PIPE, check=True).stdout
    a = np.array(Image.open(io.BytesIO(png)).convert('RGBA'))
    known = a[..., 3] > 0
    if known.any():
        rgb = a[..., :3].astype(np.float64)
        for _ in range(64):
            if known.all():
                break
            acc, n = np.zeros_like(rgb), np.zeros(known.shape)
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                k = np.roll(known, (dy, dx), (0, 1))
                acc += np.roll(rgb, (dy, dx), (0, 1)) * k[..., None]
                n += k
            new = ~known & (n > 0)
            rgb[new] = acc[new] / n[new][:, None]
            known |= new
        a[..., :3] = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
    return a


# The launcher's own sprite material (ui_texture.nefx2, white, one texture): everything before its strings. The seventh
# and eighth words and the word before ffffffff follow from the length of the texture's path.
MATERIAL = (
    '050000000100000028000000300000005a000000ab000000{e:08x}{f:08x}000000000100000003000400010000001000000000'
    '0000000000000000000000000000000a000000010000000600000003000000040000000000000024000000100000000000000021'
    '00000001000000030004000100000010000000000000001000000014000000000000003400000001000000060000000100000004'
    '0000000000000020000000240000000000000043000000020000000200000001000000{n:08x}ffffffff0000000000000000000'
    '000000000803f0000803f0000803f0000803f000000000000803f0000803f0000803f0000803f000000000000000028000000')


def material(tex):
    n = len(tex) + 1
    le = lambda v: int.from_bytes(v.to_bytes(4, 'little'), 'big')  # noqa: E731
    head = bytes.fromhex(MATERIAL.format(e=le(0xab + n), f=le(0xab + 2 * n), n=le(n)))
    t = tex.encode() + b'\0'
    return (head + b'eaid://shader_package/ui/ui_texture.nefx2\0me_colour\0me_diffuseTexHeapIndex\0'
            b'me_finalColourTint\0me_useUberData\0me_diffuseTex\0' + t + t + b'PerMaterial\0')


def sprite_resources(folder, name, img):
    """-> (the emb path a quad binds, [(resource, type, fragments)])"""
    h, w = img.shape[:2]
    assert h % 4 == 0 and w % 4 == 0, (name, w, h)
    tex = f'{P}art/osd/textures/{folder}/{name}.tif'
    mat = f'{P}art/osd/materials/{folder}/{name}.material'
    eb = f'{P}art/osd/components/{folder}/{name}.emb?context=default'
    pix = bc7.encode(img)
    err = np.abs(bc7.decode6(pix, w, h).astype(int) - img.astype(int)).mean()
    assert err < 4, (name, 'bc7 error', err)
    return eb, [
        (tex + '.image', 'GfxSurfaceRes', [struct.pack('<10I', 2, 0x108, SRGB7, w, h, 1, 1, 1, 0, 0), pix]),
        (tex, 'GfxSRVResource', [struct.pack('<6I', 5, SRGB7, 0, 1, 0, 0) + (tex + '.image').encode() + b'\0']),
        (mat, 'GfxMaterialRes', [material(tex)]),
        (eb, 'GfxMatBindRes', [emb.write([('wrong_way', mat)])])]


# ---------------------------------------------------------------- scene
NOROT = [-0.0, -0.0, 0.0, -1.0]
FACE = [-0.7071070075035095, -0.0, 0.0, -0.7071070075035095]


def f32(v):
    return struct.unpack('<f', struct.pack('<f', v))[0]


def vec(x, y, z=0.0):
    return Val('vec3', [f32(x + 0.0), f32(y + 0.0), f32(z), 0.0])


class Scene:
    """One HUD element: nested groups (nulls), quads and texts. Every element's name is unique."""

    def __init__(self, path, ns):
        self.path, self.ns, self.names = path, ns, set()
        self.root = self._el('Scene Root', 'eScene', [])
        self.root.set('params', Arr([param(S('eScene'), 'className')]))
        self.root.set('rotation', Val('quat', [0.0] * 4))

    def _el(self, name, cls, extra, pos=(0, 0), scale=(1, 1, 1), rot=NOROT):
        assert name not in self.names, name
        self.names.add(name)
        ps = [param(S(cls), 'className'), param(S(str(uuid.uuid5(uuid.NAMESPACE_URL, self.ns + '/' + name))), 'guid')]
        ps += [param(Val('quat', NOROT), 'pivotRot'), param(Val('vec3', [0.0, 0.0, -0.0, 0.0]), 'pivotTrans'),
               param(Val('quat', NOROT), 'scaleRot')] + extra
        own = ('className', 'guid', 'isHidden', 'maxExtents', 'minExtents', 'pivotRot', 'pivotTrans',
               'scaleRot')                # the stock order
        ps = [i for k in own for i in ps if i['name'].value == k] + [i for i in ps if i['name'].value not in own]
        return Obj([('params', Arr(ps)), ('rotation', Val('quat', list(rot))), ('geoms', Arr()), ('elementId', Val('ui32', 0)),
                    ('children', Arr()), ('scale', vec(*scale)), ('name', S(name)),
                    ('position', vec(pos[0] / 100, 0 - pos[1] / 100)), ('typeName', Val('shnm', cls.encode().ljust(16, b'\0'))),
                    ('anims', Arr())])

    def add(self, parent, o):
        (parent or self.root)['children'].items.append(o)
        return o

    def point(self, name, x, y):
        return self.add(None, self._el(name, 'ePoint', [], (x, y)))

    def null(self, parent, name, x=0, y=0, hidden=False, scale=1):
        o = self._el(name, 'eNull', [param(Val('bool', True), 'isHidden')] if hidden else [], (x, y), (scale,) * 3)
        return self.add(parent, o)

    def quad(self, parent, name, eb, x, y, w, h, layer, hidden=False):
        """The sprite with its top left at (x, y)."""
        o = self._el(name, 'eNull', [param(vec(.5, 0, .5), 'maxExtents'), param(vec(-.5, 0, -.5), 'minExtents'),
                                     param(Val('si32', layer), 'eLayer.layer'), param(Val('bool', False), 'eLayer.layerIsOffset')]
                     + ([param(Val('bool', True), 'isHidden')] if hidden else []),
                     (x + w / 2, y + h / 2), (w / 100, 1, h / 100), FACE)
        g = copy.deepcopy(self.geom)
        g.set('materialid', S(eb))
        o['geoms'].items.append(g)
        return self.add(parent, o)

    def text(self, parent, name, x, mid, cap, style, align, box, layer=40):
        """The game's own text: capitals `cap` px high, centred on y = mid, anchored at x. The size is the holder's."""
        em = int(style.split('_')[-2]) * CAP_EM
        k = cap / em
        hold = self.null(parent, name + '_sz', x, mid + cap / 2, scale=k)
        fl = lambda v: Val('fp32', f32(v))  # noqa: E731
        o = self._el(name, 'eText', [])
        ps = [(fl(box / 100 / k), 'boxWidth'), (S('eText'), 'className'), (Val('bool', False), 'document'), None,
              (S(align), 'halign'), (fl(0), 'maskHeight'), (fl(0), 'maskWidth'), (Val('quat', NOROT), 'pivotRot'),
              (Val('vec3', [0.0, 0.0, -0.0, 0.0]), 'pivotTrans'), (fl(0), 'previewDepth'), (fl(0), 'previewHeight'),
              (fl(0), 'previewWidth'), (Val('quat', NOROT), 'scaleRot'), (S(style), 'style'), (S('upper'), 'textcase'),
              (S('none'), 'wrapping'), (Val('si32', layer), 'eLayer.layer'), (Val('bool', False), 'eLayer.layerIsOffset')]
        guid = next(i for i in o['params'] if i['name'].value == 'guid')
        o.set('params', Arr([guid if p is None else param(*p) for p in ps]))
        return self.add(hold, o)

    def to_bytes(self, shell):
        """shell: the bytes of a stock one-scene .idf, for the document's own fields."""
        p = Pkg(shell)
        e = p.root['scenelist'][0]
        ids, names = [], []

        def walk(o, path):
            q = path + [o['name'].value]
            o.set('elementId', Val('ui32', djb2('.'.join(q[1:]) or q[0])))
            ids.append(o['elementId'].value)
            names.append(djb2(q[-1]))
            for c in o['children']:
                walk(c, q)
        walk(self.root, [])
        assert len(set(ids)) == len(ids) and len(set(names)) == len(names), 'id collision'
        e.set('scene', self.root)
        e.set('name', Val('ui64', component_id(self.path)))
        e.set('nodeidlookup', Arr([Val('ui32', n) for n in sorted(names)]))
        out = p.to_bytes()
        assert same(p.root, Pkg(out).root) and aligned(out)
        return out


def wrong_way_geom(ww):
    """the stock quad's geometry entry, checked to be the 1 x 1 quad in slot wrong_way"""
    def find(o):
        if o['name'].value == 'wrong_way':
            return o
        for c in o['children']:
            r = find(c)
            if r:
                return r
    q = find(Pkg(ww).root['scenelist'][0]['scene'])
    ext = {i['name'].value: i['value'].value for i in q['params'] if 'Extents' in i['name'].value}
    assert [round(ext['maxExtents'][i] - ext['minExtents'][i], 3) for i in (0, 2)] == [1.0, 1.0], ext
    return q['geoms'][0]


# ---------------------------------------------------------------- template
UIGP, UITB = 1346849109, 1112295765
GROUP_B = [1279607374, 1128546894, 1196245582, 1297498702, 1128677966, 1312899662, 1128350286, 1397703246, 1096303182, 1330463310]
TEXT_B = [1279607374, 1196245582, 1397703246, 1096303182, 1330463310]
VM = '#view_model_data.'


def node(name, typ=UIGP, el=None, props=(), kids=()):
    d = dict(props)
    items = [(k, d.pop(k)) for k in ('localise', 'colourOverride') if k in d]
    items += [('id', Val('ui32', 0)), ('version', Val('ui32', 0)), ('type', Val('ui32', typ))]
    items += [('visible', d.pop('visible'))] if 'visible' in d else []
    items += [('nameId', Val('ui32', djb2(name))), ('name', S(name))] + list(d.items())
    lay = [Arr([obj(nodeId=Val('ui32', djb2(el)), debugName=S(el))])] if el else []
    return Arr([Obj(items), Arr(kids), Arr(), Arr(), Arr(lay), Arr(),
                Arr([obj(type=Val('ui32', b)) for b in (GROUP_B if typ == UIGP else TEXT_B)]), Arr()])


def shown(leaf):
    return {'visible': obj(value=Val('bool', False), dbentry=S(VM + leaf))}


def show(leaf, el, *kids, name=None):
    """element `el` is visible while the leaf is true"""
    return node(name or 'v_' + el, el=el, props=shown(leaf), kids=kids)


def colour(el, rgba):
    v = bytes.fromhex(rgba.lstrip('#'))
    return node('c_' + el, el=el, props={'colourOverride': obj(value=Val('rgba', v if len(v) == 4 else v + b'\xff'))})


def words(el, literal=None, leaf=None):
    t = obj(value=S(literal or ''), **({'dbentry': S(VM + leaf)} if leaf else {}))
    return node('t_' + el, UITB, el, {'text': t} if leaf else {'localise': obj(value=Val('bool', False)), 'text': t})


def template(stock, name, scene_path, key, kids, look_back=None):
    """A templates file with one HUD element: the stock hud_indicator_wrong_way (the HUD editor's on/off and nothing else)
    with another name, scene and nodes. look_back: the part's name in Project Halo's option "Hide HUD when looking back";
    Halo turns view_model_data.hud_rv_<part> on while the rear camera is shown. Without Halo nobody writes it: shown."""
    p = Pkg(stock)
    t = next(x for x in p.root['Templates'] if x[0]['name'].value == 'hud_indicator_wrong_way')
    t[0].set('name', S(name))
    if look_back:
        at = [k for k, _v in t[0].items].index('nameId')
        t[0].items.insert(at, ('visible', obj(dbentrynegate=Val('bool', True), value=Val('bool', True),
                                              dbentry=S(VM + 'hud_rv_' + look_back))))
    c = t[5][0]
    assert c['componentId'].value == component_id(WW_SCENE)
    c.set('componentId', Val('ui64', component_id(scene_path)))
    c.set('debugName', S(scene_path.removesuffix('.idf')))
    c.set('name', S(key))
    osd = t[1][0]
    assert osd[0]['name'].value == 'osd_visibility_option' and osd[0]['visible']['dbentry'].value == 'visible'
    for cmd in osd[2]:                    # they fed the wrong-way sign's nodes, which are gone
        cmd.set('signals', Arr())
    osd.items[1] = Arr(kids)
    for g in (t[2], t[3]):                # the element's own commands and events: their targets have new names
        for cmd in g:
            for sig in cmd['signals']:
                to = sig['to_object_name'].value.replace('hud_indicator_wrong_way', name, 1)
                assert to in (name, name + '.osd_visibility_option'), to
                sig.set('to_object_name', S(to))
                sig.set('to_object', Val('ui32', djb2(to)))
    ids = set()

    def fix(n, path):
        q = path + [n[0]['name'].value]
        i = djb2('.'.join(q))
        assert i not in ids, q
        ids.add(i)
        n[0].set('id', Val('ui32', i))
        n[0].set('nameId', Val('ui32', djb2(q[-1])))
        for k in n[1]:
            fix(k, q)
    fix(t, [])
    p.root.set('Templates', Arr([t]))
    # a fresh value table: the stock one carries every other template's strings
    q = Pkg.empty(stock)
    q.root = p.root
    out = q.to_bytes()
    assert same(q.root, Pkg(out).root) and aligned(out)
    assert b'wrong_way' not in out and b'driving_forward' not in out
    return out


def layout(stock, key, tmpl, scene_path, anchor, x, y):
    """hud_layouts.uidl with the element in the 'default' layout (every session). The launcher merges the entries of
    several addons node by node."""
    p = Pkg(stock)
    default = next(v for v in p.root['layouts'] if v['id'].value == 'default')['components']
    assert all(c['nameId'].value != key for c in default)
    e = copy.deepcopy(next(c for c in default if c['nameId'].value == 'lap_counter'))
    for k, v in (('target', S(anchor)), ('eDynamicLayout.dynamicTemplate', S(tmpl)), ('eDynamicLayout.dynamicKey', S(key)),
                 ('xref', Val('ui64', component_id(scene_path))), ('position', vec(x / 100, 0 - y / 100)), ('nameId', S(key))):
        assert k in e, k
        e.set(k, v)
    default.items.append(e)
    out = p.to_bytes()
    assert aligned(out)
    return out


# ---------------------------------------------------------------- archives
def game_file(rel):
    """The stock archive: the launcher's baseline copy when it has one, else the game folder's own file."""
    g = os.environ.get('F1_25_DIR') or os.path.expanduser('~/.steam/steam/steamapps/common/F1 25')
    return os.path.join(g, rel)


def read(rel, names):
    from compression import zstd
    from erpmeta import index
    path = game_file(rel)
    hdr, res = index(path)
    off = struct.unpack_from('<QQQ', hdr, 0x10)[2]
    out = {}
    with open(path, 'rb') as f:
        for r in res:
            if r[0] in names:
                fs = []
                for _fn, o, _size, _fl, comp, packed in r[3]:
                    f.seek(off + o)
                    b = f.read(packed)
                    fs.append(zstd.decompress(b) if comp == E.ZSTD else b)
                out[r[0]] = fs
    missing = set(names) - set(out)
    assert not missing, (rel, missing)
    return out


def write_erp(path, ref_rel, resources):
    a = E.Archive(game_file(ref_rel))
    for n, t, fr, like in resources:
        a.add(n, t, fr, like)
    size = a.write(path)
    back = E.read_all(path)
    assert all(back[n][1] == list(fr) for n, t, fr, like in resources) and len(back) == len(resources)
    return size
