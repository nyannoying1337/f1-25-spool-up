"""Read and write the game's '!pkg' documents (UI scenes .idf, templates .ui, layouts .uidl), byte for byte.

Obj = ordered (key, node) list, Arr = list, Val = typed value. A reference is type << 24 | index; type 0x80 is an
offset to an object or list, the rest index the value tables behind '!vca' (0 = strings, by byte offset)."""
import struct


class Val:
    __slots__ = ('type', 'value')

    def __init__(self, type, value):
        self.type, self.value = type, value

    def __repr__(self):
        return f'{self.type}:{self.value!r}'


class Arr:
    __slots__ = ('items', 'tag')

    def __init__(self, items=(), tag=b'!ili'):
        self.items, self.tag = list(items), tag

    def __iter__(self):
        return iter(self.items)

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        return self.items[i]


class Obj:
    __slots__ = ('items', 'tag')

    def __init__(self, items=(), tag=b'!idi'):
        self.items, self.tag = [list(i) for i in items], tag

    def get(self, k, default=None):
        for a, b in self.items:
            if a == k:
                return b
        return default

    def __contains__(self, k):
        return any(a == k for a, _ in self.items)

    def __getitem__(self, k):
        v = self.get(k)
        if v is None:
            raise KeyError(k)
        return v

    def set(self, k, v):
        for it in self.items:
            if it[0] == k:
                it[1] = v
                return
        self.items.append([k, v])

    def drop(self, k):
        self.items = [i for i in self.items if i[0] != k]


def tables(d):
    o = struct.unpack_from('<I', d, 12)[0] & 0xffffff
    assert d[o:o + 4] == b'!vca', d[o:o + 4]
    n = struct.unpack_from('<I', d, o + 4)[0]
    return o, [struct.unpack_from('<I', d, o + 8 + 4 * i)[0] & 0x7fffffff for i in range(n)]


def fnv32(s):
    h = 0x811c9dc5
    for c in s.encode():
        h = ((h ^ c) * 0x01000193) & 0xffffffff
    return h


FMT = {'ui64': '<Q', 'ui32': '<I', 'si32': '<i', 'fp32': '<f', 'bool': '<?', 'ui08': '<B', 'ui16': '<H', 'vec3': '<4f',
       'vec4': '<4f', 'quat': '<4f', 'vec2': '<2f'}


class Pkg:
    """A document: root plus its value tables. Tables only grow, so untouched values keep their index."""

    def __init__(self, d):
        self.head = d[:16]
        o, ts = tables(d)
        self.types, self.vals, self.index, self.size = [], {}, {}, {}
        self.str_at, self.strings = {}, bytearray()
        for t in ts:
            tag = d[t:t + 4]
            if tag == b'!sbi':
                n = struct.unpack_from('<I', d, t + 4)[0]
                self.strings = bytearray(d[t + 8:t + 8 + n])
                self.types.append('stri')
            else:
                assert tag == b'!vbi', tag
                ty = d[t + 4:t + 8].decode()
                n, sz = struct.unpack_from('<II', d, t + 8)
                self.types.append(ty)
                self.size[ty] = sz
                self.vals[ty] = [d[t + 16 + i * sz:t + 16 + (i + 1) * sz] for i in range(n)]
                self.index[ty] = {}
                for i, v in enumerate(self.vals[ty]):
                    self.index[ty].setdefault(v, i)
        p = 0
        while p < len(self.strings):
            n, k = self._len(p)
            self.str_at.setdefault(bytes(self.strings[p + k:p + k + n]), p)
            p += k + n + 1
        self.d, self.memo = d, {}
        self.root = self._node(struct.unpack_from('<I', d, 8)[0])
        del self.d, self.memo

    @classmethod
    def empty(cls, like):
        """A document with like's header and value types but no values."""
        p = cls(like)
        p.vals, p.index = {t: [] for t in p.vals}, {t: {} for t in p.index}
        p.str_at, p.strings = {}, bytearray()
        return p

    def _len(self, p):
        """length prefix: one byte, or 0xff and the length as four bytes"""
        n = self.strings[p]
        return (n, 1) if n < 0xff else (struct.unpack_from('<I', self.strings, p + 1)[0], 5)

    def _str(self, p):
        n, k = self._len(p)
        return self.strings[p + k:p + k + n].decode()

    def _node(self, ref):
        t, i = ref >> 24, ref & 0xffffff
        if t != 0x80:
            ty = self.types[t]
            if ty == 'stri':
                return Val('stri', self._str(i))
            raw = self.vals[ty][i]
            f = FMT.get(ty)
            if f is None or struct.calcsize(f) != len(raw):
                return Val(ty, raw)
            v = struct.unpack(f, raw)
            return Val(ty, list(v) if len(v) > 1 else v[0])
        d, tag = self.d, self.d[i:i + 4]
        n = struct.unpack_from('<I', d, i + 4)[0]
        if tag == b'!ili':
            return Arr([self._node(struct.unpack_from('<I', d, i + 8 + 4 * k)[0]) for k in range(n)])
        assert tag == b'!idi', (hex(i), tag)
        o = Obj()
        assert n >> 24 == 1
        for k in range(n & 0xffffff):
            kr, vr, h = struct.unpack_from('<III', d, i + 8 + 12 * k)
            key = self._str(kr)
            assert h == fnv32(key), key
            o.items.append([key, self._node(vr)])
        return o

    def _sref(self, s):
        b = s.encode()
        if b not in self.str_at:
            self.str_at[b] = len(self.strings)
            self.strings += bytes([len(b)]) if len(b) < 0xff else b'\xff' + struct.pack('<I', len(b))
            self.strings += b + b'\0'
        return self.str_at[b]

    def _vref(self, v):
        if v.type == 'stri':
            return self._sref(v.value)
        if v.type not in self.types:
            self.types.append(v.type)
            self.size[v.type] = struct.calcsize(FMT[v.type])
            self.vals[v.type], self.index[v.type] = [], {}
        if isinstance(v.value, bytes):
            raw = v.value
        else:
            f = FMT[v.type]
            raw = struct.pack(f, *v.value) if isinstance(v.value, (list, tuple)) else struct.pack(f, v.value)
        ix = self.index[v.type]
        if raw not in ix:
            ix[raw] = len(self.vals[v.type])
            self.vals[v.type].append(raw)
        return self.types.index(v.type) << 24 | ix[raw]

    def to_bytes(self):
        """Objects breadth first, then the tables: the order the game's own files have."""
        queue, at, pos = [self.root], {}, 16
        i = 0
        while i < len(queue):
            n = queue[i]
            at[id(n)] = pos
            pos += 8 + (4 if isinstance(n, Arr) else 12) * len(n.items)
            queue += [c for c in (n.items if isinstance(n, Arr) else [x[1] for x in n.items]) if not isinstance(c, Val)]
            i += 1
        assert len({id(n) for n in queue}) == len(queue), 'a node is used twice: copy it'
        ref = lambda c: self._vref(c) if isinstance(c, Val) else 0x80000000 | at[id(c)]  # noqa: E731
        out = bytearray()
        for n in queue:
            if isinstance(n, Arr):
                out += struct.pack('<4sI', b'!ili', len(n.items)) + b''.join(struct.pack('<I', ref(c)) for c in n.items)
            else:
                out += struct.pack('<4sI', b'!idi', len(n.items) | 1 << 24)
                for k, c in n.items:
                    out += struct.pack('<III', self._sref(k), ref(c), fnv32(k))
        vca = 16 + len(out)
        o, tabs = vca + 8 + 4 * len(self.types), []
        offs = []
        for ty in self.types:
            # The game reads vectors with aligned loads: a table of 16 byte values starts at a multiple of 16, one of 8
            # byte values at a multiple of 8 (all 466 stock HUD files); elsewhere the game crashes while it loads.
            gap = -o % max(4, min(16, self.size.get(ty, 4)))
            if gap:
                tabs.append(b'\0' * gap)
                o += gap
            offs.append(o)
            if ty == 'stri':
                t = struct.pack('<4sI', b'!sbi', len(self.strings)) + bytes(self.strings)
            else:
                vs = self.vals[ty]
                t = struct.pack('<4s4sII', b'!vbi', ty.encode(), len(vs), self.size[ty]) + b''.join(vs)
            t += b'\0' * (-len(t) % 4)
            tabs.append(t)
            o += len(t)
        return (self.head[:12] + struct.pack('<I', 0x80000000 | vca) + bytes(out)
                + struct.pack('<4sI', b'!vca', len(self.types)) + b''.join(struct.pack('<I', 0x80000000 | x) for x in offs)
                + b''.join(tabs))


def aligned(d):
    """Every value table of the document starts where the game can load it."""
    for t in tables(d)[1]:
        if d[t:t + 4] == b'!vbi' and t % max(4, min(16, struct.unpack_from('<I', d, t + 12)[0])):
            return False
    return True


def same(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, Val):
        return a.type == b.type and repr(a.value) == repr(b.value)
    if isinstance(a, Arr):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return len(a.items) == len(b.items) and all(x[0] == y[0] and same(x[1], y[1]) for x, y in zip(a.items, b.items))
