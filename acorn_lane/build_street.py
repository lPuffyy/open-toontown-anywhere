"""Acorn Lane built from scratch: our own road layout, lots, shops, Cog paths and visibility groups.

The road pieces, textures, shops and signs come from the game's own files (the dirt road and grass of Garden Grove, the wooden buildings of
Donald's Dock, the warm houses of Toontown Central); the layout is ours.

  python build_street.py <extracted dna folder> <output folder>      (writes outdoor_zone_6100.dna, storage_OZ_town.dna, titles_block.txt)

Conventions (found by measuring the game's pieces):
  * a straight road piece street_LxW covers x 0..L, y 0..40 (the road is the middle 20, a 10 wide grass strip each side); a piece placed
    with heading H is turned about its origin; a building faces local -y, so heading 0 faces south, 90 east, 180 north, 270 west
  * building origins sit 40 from the road's centre line (a 20 wide plate in front of the strip); a landmark's origin is the middle of its
    front, a flat building's is the end of its front and it runs along local +x
"""
import hashlib
import math
import os
import random
import re
import sys

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
random.seed(61)

# ---------------------------------------------------------------------------------------------------------------------------------
# the road network (every coordinate is a multiple of 20)
NODES = {'A': (-200, 0), 'J1': (-80, 0), 'J2': (60, 0), 'E': (240, 0), 'P1': (-80, 200), 'P2': (60, 160), 'P3': (60, -200)}
SEGS = [('A', 'J1'), ('J1', 'J2'), ('J2', 'E'), ('J1', 'P1'), ('J2', 'P2'), ('J2', 'P3')]
TUNNEL_NODE = 'A'
HQ_NODE = 'P1'                       # the Toon HQ closes the end of this branch

# the shops: block -> (model, kind, (line 1, line 2)); the interior zone of a block is 6600 + block (see NPCToons, TTLocalizerEnglish)
SHOPS = {
    15: ('DD_A1', 'A', ('Nutty Squirrel', 'Cafe')), 30: ('TT_A3', 'A', ('Chestnut', 'Roasters')),
    37: ('DD_A2', 'A', ('Woodpecker', 'Plumbing')), 35: ('DD_A2', 'A', ('Squirrel Away', 'Savings')),
    17: ('TT_A2', 'A', ('Pine Cone', 'Pillows')), 21: ('DD_A1', 'A', ('Oak & Awe', 'Antiques')),
    26: ('DD_A2', 'A', ('Bark Avenue', 'Pet Spa')), 33: ('DD_A2', 'A', ('Mighty Oaks', 'Lumber')),
    28: ('TT_A3', 'A', ('Timber!', 'Furniture')), 19: ('DD_A1', 'A', ('Acorn Squash', 'Gym')),
    11: ('TT_A2', 'A', ('Nutcracker', 'Dental')),
    27: ('DD_B1', 'B', ('Sap Happy', 'Syrup Co.')), 9: ('DD_B2', 'B', ('Twig & Berry', 'Tailors')), 4: ('TT_B2', 'B', ('Branch Out', 'Bank')),
    36: ('DD_C1', 'C', ('Hollow Log', 'Hotel')), 5: ('TT_C1', 'C', ('Leaf It To Us', 'Landscaping')), 10: ('DD_C1', 'C', ('Seedling', 'Day Care')),
}
KIND = {'A': (40, 1.3), 'B': (20, 1.05), 'C': (35, 1.4)}      # lot width, scale of the model (models are 29.5 / 18.4 / 24.4 wide)
HQ_BLOCK, HQ_MODEL, HQ_WIDTH, HQ_SCALE = 2, 'hqTT', 40, 1.12
SLOT_PATTERN = [40, 25, 20, 40, 35, 20, 40, 15, 40, 35, 25, 40, 20, 40, 35, 25, 40, 15]
SIGN_INK, DOOR_COLOR = '0.35 0.18 0.08 1', '0.62 0.42 0.25 1'
PALETTE = [(0.87, 0.69, 0.42), (0.75, 0.50, 0.30), (0.55, 0.75, 0.40), (0.96, 0.84, 0.55), (0.80, 0.45, 0.30), (0.62, 0.85, 0.50),
           (0.90, 0.62, 0.35), (0.70, 0.60, 0.40), (0.45, 0.65, 0.35), (0.98, 0.90, 0.70)]
SWAP = {'wall_sm_brick_pink_ur': 'wall_lg_brick_ur', 'window_flower_porthole_ur': 'window_porthole_ur', 'window_flower_porthole_ul': 'window_porthole_ul',
        'window_sm_pointed_DG_ur': 'window_sm_pointed_ur', 'window_sm_pointed_DG_ul': 'window_sm_pointed_ul',
        'window_md_curved_DG_ur': 'window_md_curved_ur', 'window_md_curved_DG_ul': 'window_md_curved_ul'}
TEXTURES = ['texture [ "street_street_DG_tex" ]', 'texture [ "street_sidewalk_DG_tex" ]', 'texture [ "street_curb_DG_tex" ]']
TREES = ['prop_tree_fat_ul', 'prop_tree_fat_ur', 'prop_tree_large_woodbox_ul', 'prop_tree_large_woodbox_ur', 'prop_tree_small_woodbox_ul',
         'prop_tree_small_woodbox_ur', 'prop_tree_DG_ul', 'prop_tree_DG_ur', 'prop_tree_large_ul', 'prop_tree_large_ur']
ZONE_CELL = 100
SPACING = 10


def read(path):
    with open(path, newline='') as f:
        return f.read().replace('\r\n', '\n').split('\n')


def block_end(lines, start):
    depth = 0
    for i in range(start, len(lines)):
        s = re.sub(r'"[^"]*"', '""', lines[i])
        depth += s.count('[') - s.count(']')
        if depth == 0:
            return i
    raise ValueError('unbalanced block at %d' % start)


def text_blocks(word, indent):
    pad = ' ' * indent
    out = []
    for ch in word:
        out += [pad + 'text [', pad + ' letters [ "%s" ]' % ch, pad + ']']
    return out


def num(v):
    return '%g' % round(v, 4)


# ---------------------------------------------------------------------------------------------------------------------------------
# flat buildings: wall styles harvested from Oak Street, with our colours
def pick_colour(color):
    h = int(hashlib.md5(' '.join(color).encode()).hexdigest(), 16)
    return PALETTE[h % len(PALETTE)]


def restyle(lines):
    stack, out = [], []
    for ln in lines:
        raw = re.sub(r'"[^"]*"', '""', ln)
        opens, closes = raw.count('['), raw.count(']')
        st = ln.strip()
        m = re.match(r'color \[ ([-\d.e]+) ([-\d.e]+) ([-\d.e]+) ([-\d.e]+) \]$', st)
        if m and opens == closes:
            names = [s.split(' ')[0] for s in stack]
            if ('wall' in names or 'cornice' in names) and 'windows' not in names and 'sign' not in names:
                r, g, b = pick_colour(m.groups()[:3])
                ln = ln[:len(ln) - len(ln.lstrip())] + 'color [ %g %g %g 1 ]' % (r, g, b)
        elif opens > closes:
            stack.append(st)
        elif closes > opens:
            for _ in range(closes - opens):
                if stack:
                    stack.pop()
        for old, new in SWAP.items():
            ln = ln.replace('"%s"' % old, '"%s"' % new)
        out.append(ln)
    return out


def harvest_flats(lines):
    """width -> list of bodies (the wall blocks, without the props that sat on the Garden Grove buildings)."""
    bodies = {}
    i = 0
    while i < len(lines):
        if re.match(r'\s*flat_building "tb\d+:random_DNARoot" \[$', lines[i]):
            end = block_end(lines, i)
            seg = lines[i + 1:end]
            width, body, j = None, [], 0
            while j < len(seg):
                s = seg[j].strip()
                if s.startswith('width ['):
                    width = int(float(re.findall(r'\[ ([\d.]+) \]', s)[0]))
                elif s.startswith('wall ['):
                    k = block_end(seg, j)
                    body += seg[j:k + 1]
                    j = k
                j += 1
            if width in (10, 15, 20, 25) and body and 'suit_build' not in '\n'.join(body):
                bodies.setdefault(width, []).append(restyle(body))
            i = end
        i += 1
    return bodies


# ---------------------------------------------------------------------------------------------------------------------------------
# geometry helpers
def heading_for_facing(f):
    return {(0, -1): 0, (1, 0): 90, (0, 1): 180, (-1, 0): 270}[f]


def rot(h, v):
    c, s = round(math.cos(math.radians(h))), round(math.sin(math.radians(h)))
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c)


class Zones:
    def __init__(self):
        self.keys = {}

    def key(self, x, y):
        return (int(math.floor(x / ZONE_CELL)), int(math.floor(y / ZONE_CELL)))


# ---------------------------------------------------------------------------------------------------------------------------------
class Street:
    def __init__(self, flats):
        self.flats = flats
        self.pieces = []        # (code, x, y, heading)
        self.plates = []        # (x, y)
        self.buildings = []     # dict(kind, ...)
        self.props = []         # (code, x, y, h, scale)
        self.pts = []           # (type, x, y, block)
        self.edges = []         # (a, b, x, y)  x,y = where the edge is (for the zone)
        self.occupied = set()
        self.deg = {n: 0 for n in NODES}
        for a, b in SEGS:
            self.deg[a] += 1
            self.deg[b] += 1
        self.arms = {n: [] for n in NODES}
        for a, b in SEGS:
            self.arms[a].append(self.unit(a, b))
            self.arms[b].append(self.unit(b, a))
        self.lane_pts = {}      # (seg index, side) -> list of (u, point index)
        self.shop_slots = []

    @staticmethod
    def unit(a, b):
        ax, ay = NODES[a]
        bx, by = NODES[b]
        return ((bx > ax) - (bx < ax), (by > ay) - (by < ay))

    def junction(self, n):
        return self.deg[n] >= 3

    def point(self, kind, x, y, block=0):
        self.pts.append((kind, x, y, block))
        return len(self.pts) - 1

    def edge(self, a, b, x, y):
        self.edges.append((a, b, x, y))
        self.edges.append((b, a, x, y))

    # -- roads -----------------------------------------------------------------------------------------------------------------
    def mark(self, x0, y0, x1, y1):
        for ix in range(int(x0 // 20), int(x1 // 20)):
            for iy in range(int(y0 // 20), int(y1 // 20)):
                self.occupied.add((ix, iy))

    def roads(self):
        for n, (cx, cy) in NODES.items():
            if not self.junction(n):
                continue
            arms = set(self.arms[n])
            if len(arms) == 4:
                self.pieces.append(('street_4way_intersection', cx - 20, cy - 20, 0))
            else:
                missing = next(d for d in [(0, -1), (1, 0), (0, 1), (-1, 0)] if d not in arms)          # the arm that is not there
                branch = next(d for d in arms if (-d[0], -d[1]) not in arms) if False else None
                # the T's branch is the arm without a partner opposite it
                branch = next(d for d in arms if (-d[0], -d[1]) not in arms)
                h = {(0, -1): 0, (1, 0): 90, (0, 1): 180, (-1, 0): 270}[branch]
                ox, oy = rot(h, (20, 20))
                self.pieces.append(('street_t_intersection', cx - ox, cy - oy, h))
            self.mark(cx - 20, cy - 20, cx + 20, cy + 20)
        for a, b in SEGS:
            d = self.unit(a, b)
            ax, ay = NODES[a]
            bx, by = NODES[b]
            s = 20 if self.junction(a) else 0
            t = 20 if self.junction(b) else 0
            horiz = d[1] == 0
            if horiz:
                lo, hi = sorted([ax + d[0] * s, bx - d[0] * t])
                y = ay
            else:
                lo, hi = sorted([ay + d[1] * s, by - d[1] * t])
                x = ax
            u = lo
            while u < hi:
                left = hi - u
                ln = 80 if left >= 80 else 40 if left >= 40 else 20
                code = 'street_%dx40' % ln
                if horiz:
                    self.pieces.append((code, u, y - 20, 0))
                    self.mark(u, y - 20, u + ln, y + 20)
                else:
                    self.pieces.append((code, x + 20, u, 90))
                    self.mark(x - 20, u, x + 20, u + ln)
                u += ln

    def plates_around(self):
        cells = set()
        for a, b in SEGS:
            ax, ay = NODES[a]
            bx, by = NODES[b]
            d = self.unit(a, b)
            ext_a = 60 if not self.junction(a) else 0
            ext_b = 60 if not self.junction(b) else 0
            if d[1] == 0:
                x0, x1 = sorted([ax - d[0] * ext_a, bx + d[0] * ext_b])
                self.cover(cells, x0, ay - 80, x1, ay + 80)
            else:
                y0, y1 = sorted([ay - d[1] * ext_a, by + d[1] * ext_b])
                self.cover(cells, ax - 80, y0, ax + 80, y1)
        free = cells - self.occupied
        done = set()
        for ix, iy in sorted(free):
            if (ix, iy) in done:
                continue
            block = {(ix, iy), (ix + 1, iy), (ix, iy + 1), (ix + 1, iy + 1)}
            if block <= free and not (block & done) and ix % 2 == 0 and iy % 2 == 0:
                self.plates.append((ix * 20, iy * 20, 40))       # one 40 x 40 tile instead of four 20 x 20: fewer pieces for a phone to draw
                done |= block
        for ix, iy in sorted(free - done):
            self.plates.append((ix * 20, iy * 20, 20))

    @staticmethod
    def cover(cells, x0, y0, x1, y1):
        for ix in range(int(x0 // 20), int(x1 // 20)):
            for iy in range(int(y0 // 20), int(y1 // 20)):
                cells.add((ix, iy))

    # -- lots ------------------------------------------------------------------------------------------------------------------
    def frontages(self):
        """Every side of every road: (seg index, side, u range, centre line coordinate, horizontal?)."""
        out = []
        for i, (a, b) in enumerate(SEGS):
            d = self.unit(a, b)
            ax, ay = NODES[a]
            bx, by = NODES[b]
            horiz = d[1] == 0
            s = 20 if self.junction(a) else 0
            t = 20 if self.junction(b) else 0
            if not horiz:
                # (the side streets' lots stay clear of the main road's corner lots, which are 40 deep)
                s = s + 50 if self.junction(a) else s
                t = t + 50 if self.junction(b) else t
            if horiz:
                lo, hi = sorted([ax + d[0] * s, bx - d[0] * t])
                for side in (1, -1):
                    out.append((i, side, lo, hi, ay, True))
            else:
                lo, hi = sorted([ay + d[1] * s, by - d[1] * t])
                for side in (1, -1):
                    out.append((i, side, lo, hi, ax, False))
        return out

    def slots(self):
        slots = []
        k = 0
        for i, side, lo, hi, c, horiz in self.frontages():
            u = lo
            while hi - u >= 15:
                w = SLOT_PATTERN[k % len(SLOT_PATTERN)]
                k += 1
                if w > hi - u:
                    w = hi - u
                if hi - u - w in (5, 10) and hi - u - w != 0:
                    w = hi - u
                slots.append(dict(seg=i, side=side, u0=u, w=w, c=c, horiz=horiz))
                u += w
        return slots

    def assign_shops(self, slots):
        order = list(SHOPS)
        random.shuffle(order)
        taken = set()
        last = -3
        for block in order:
            model, kind, names = SHOPS[block]
            width = KIND[kind][0]
            cand = [j for j, s in enumerate(slots) if j not in taken and s['w'] == width and j > last + 1]
            if not cand:
                cand = [j for j, s in enumerate(slots) if j not in taken and s['w'] == width]
            if not cand:
                cand = [j for j, s in enumerate(slots) if j not in taken and s['w'] >= width]
            j = cand[0]
            taken.add(j)
            last = j
            slots[j]['shop'] = block

    def front_geometry(self, slot, w=None):
        """Centre of the building's front, and the direction it faces, for a slot (or part of one)."""
        w = slot['w'] if w is None else w
        u = slot['u0'] + w / 2.0
        n = slot['side']
        if slot['horiz']:
            return (u, slot['c'] + n * 40), (0, -n)
        return (slot['c'] + n * 40, u), (-n, 0)

    def building(self, kind, F, f, width, **kw):
        self.buildings.append(dict(kind=kind, F=F, f=f, width=width, **kw))

    DEPTH = 20

    def add_boxes(self):
        """Flat buildings are single cards: give each one side walls (where no neighbour touches) and a back, so it is a box."""
        orig = list(self.buildings)

        def span(b):
            f = b['f']
            u = b['F'][0] if f[0] == 0 else b['F'][1]
            return u - b['width'] / 2.0, u + b['width'] / 2.0

        def line(b):
            f = b['f']
            return (b['F'][1] if f[0] == 0 else b['F'][0], f)

        for b in orig:
            if b['kind'] != 'flat':
                continue
            b['body'] = random.choice(self.flats[b['width']])
            F, f, w = b['F'], b['f'], b['width']
            lo, hi = span(b)
            same = [c for c in orig if c is not b and line(c) == line(b)]
            back = (-f[0], -f[1])
            D = self.DEPTH
            # the back
            self.buildings.append(dict(kind='flat', F=(F[0] + back[0] * D, F[1] + back[1] * D), f=back, width=w, body=b['body']))
            for edge, outward in ((lo, -1), (hi, 1)):
                if any(abs((span(c)[1] if outward < 0 else span(c)[0]) - edge) < 1.5 for c in same):
                    continue
                if f[0] == 0:       # the road runs along x: the side wall faces along x
                    corner = (edge, F[1])
                    g = (outward, 0)
                else:
                    corner = (F[0], edge)
                    g = (0, outward)
                centre = (corner[0] + back[0] * D / 2.0, corner[1] + back[1] * D / 2.0)
                self.buildings.append(dict(kind='flat', F=centre, f=g, width=D, body=b['body']))

    def fill_flats(self, slot):
        """A slot that is not a shop: flat buildings across its width."""
        left = slot['w']
        u0 = slot['u0']
        while left > 0:
            opts = [w for w in (25, 20, 15, 10) if w <= left and left - w not in (5,) and (left - w == 0 or left - w >= 10)]
            w = random.choice(opts) if opts else left
            part = dict(slot)
            part['u0'] = u0
            F, f = self.front_geometry(part, w)
            self.building('flat', F, f, w)
            u0 += w
            left -= w

    def lots(self):
        slots = self.slots()
        self.assign_shops(slots)
        for slot in slots:
            if 'shop' in slot:
                model, kind, names = SHOPS[slot['shop']]
                width, scale = KIND[kind]
                part = dict(slot)
                if slot['w'] > width:                       # a bigger slot: the shop in its middle, flats either side
                    extra = slot['w'] - width
                    left = dict(slot)
                    left['w'] = (extra // 20) * 10 if extra >= 20 else 0
                    if left['w'] >= 10:
                        self.fill_flats(left)
                    part['u0'] = slot['u0'] + left['w']
                    rest = dict(slot)
                    rest['u0'] = part['u0'] + width
                    rest['w'] = slot['w'] - left['w'] - width
                    part['w'] = width
                    F, f = self.front_geometry(part)
                    self.building('shop', F, f, width, block=slot['shop'], model=model, scale=scale, names=names)
                    if rest['w'] >= 10:
                        self.fill_flats(rest)
                    continue
                F, f = self.front_geometry(part)
                self.building('shop', F, f, width, block=slot['shop'], model=model, scale=scale, names=names)
            else:
                self.fill_flats(slot)
            # trees at the lot boundaries
        self.slots_all = slots
        # the end caps: a Toon HQ at one end, flats across the others
        for n in NODES:
            if self.junction(n):
                continue
            d = self.arms[n][0]
            x, y = NODES[n]
            out = (-d[0], -d[1])
            F = (x + out[0] * 20, y + out[1] * 20)
            f = d
            if n == HQ_NODE:
                self.building('hq', F, f, HQ_WIDTH)
            elif n == TUNNEL_NODE:
                continue
            else:
                for off in (-10, 10):
                    p = (F[0] + (off if f[1] != 0 else 0), F[1] + (off if f[0] != 0 else 0))
                    self.building('flat', p, f, 20)

    # -- props -----------------------------------------------------------------------------------------------------------------
    def dressing(self):
        doors = [(bd['F'], bd['f']) for bd in self.buildings if bd['kind'] in ('shop', 'hq')]
        for slot in self.slots_all:
            n = slot['side']
            for u in (slot['u0'], slot['u0'] + slot['w']):
                x, y = (u, slot['c'] + n * 27) if slot['horiz'] else (slot['c'] + n * 27, u)
                if any((x - F[0]) ** 2 + (y - F[1]) ** 2 < 22 ** 2 for F, f in doors):
                    continue                                   # not in front of a door
                if random.random() < 0.4:
                    self.props.append((random.choice(TREES), x, y, 0, 1.0 + random.random() * 0.3))
        for a, b in SEGS:
            d = self.unit(a, b)
            ax, ay = NODES[a]
            bx, by = NODES[b]
            L = abs(bx - ax) + abs(by - ay)
            for k in range(1, int(L // 60) + 1):
                for n in (1, -1):
                    if d[1] == 0:
                        x, y = ax + d[0] * k * 60 - d[0] * 0, ay + n * 17
                        self.props.append(('prop_post_one_light', x, y, 0 if n == -1 else 180, 1.0))
                    else:
                        x, y = ax + n * 17, ay + d[1] * k * 60
                        self.props.append(('prop_post_one_light', x, y, 90 if n == -1 else 270, 1.0))

    # -- the Cogs' paths -------------------------------------------------------------------------------------------------------
    def paths(self):
        centre = {}
        for n, (cx, cy) in NODES.items():
            if self.junction(n):
                centre[n] = self.point('STREET_POINT', cx, cy)
        seg_ends = {}
        door_for = {}
        for b in self.buildings:
            if b['kind'] in ('shop', 'hq'):
                f = b['f']
                door = self.point('FRONT_DOOR_POINT', b['F'][0] + f[0] * 4, b['F'][1] + f[1] * 4, b['block'] if b['kind'] == 'shop' else HQ_BLOCK)
                b['door'] = door
        for i, (a, b) in enumerate(SEGS):
            d = self.unit(a, b)
            ax, ay = NODES[a]
            bx, by = NODES[b]
            horiz = d[1] == 0
            s = 20 if self.junction(a) else 0
            t = 20 if self.junction(b) else 0
            for side in (1, -1):
                lane = side * 5
                if horiz:
                    u_a, u_b = ax + d[0] * s, bx - d[0] * t
                else:
                    u_a, u_b = ay + d[1] * s, by - d[1] * t
                us = [(u_a, 'a'), (u_b, 'b')]
                # a door point of a shop on this side joins the lane at its own coordinate
                for bd in self.buildings:
                    if 'door' not in bd or bd.get('seg') is not None:
                        continue
                u_list = []
                for bd in self.buildings:
                    if 'door' not in bd:
                        continue
                    F = bd['F']
                    fx, fy = bd['f']
                    if horiz and fx == 0 and abs(F[1] - (ay + side * 40)) < 0.01 and min(u_a, u_b) - 0.01 <= F[0] <= max(u_a, u_b) + 0.01:
                        u_list.append((F[0], bd))
                    elif (not horiz) and fy == 0 and abs(F[0] - (ax + side * 40)) < 0.01 and min(u_a, u_b) - 0.01 <= F[1] <= max(u_a, u_b) + 0.01:
                        u_list.append((F[1], bd))
                pts = []
                for u, tag in us:
                    x, y = (u, ay + lane) if horiz else (ax + lane, u)
                    pts.append((u, self.point('STREET_POINT', x, y)))
                # a point every 20 along the lane (as the game's own streets have): a Cog's route is counted in points, and the path search
                # tries every route of that many points, so a few far-apart points make it hopelessly slow
                lo_u, hi_u = min(u_a, u_b), max(u_a, u_b)
                fixed = [u for u, _ in u_list] + [lo_u, hi_u]
                step = (lo_u // SPACING + 1) * SPACING
                while step < hi_u:
                    if all(abs(step - f) >= 4 for f in fixed):
                        x, y = (step, ay + lane) if horiz else (ax + lane, step)
                        pts.append((step, self.point('STREET_POINT', x, y)))
                    step += SPACING
                for u, bd in u_list:
                    x, y = (u, ay + lane) if horiz else (ax + lane, u)
                    p = self.point('STREET_POINT', x, y)
                    pts.append((u, p))
                    self.edge(p, bd['door'], x, y)
                pts.sort()
                for (u1, p1), (u2, p2) in zip(pts, pts[1:]):
                    self.edge(p1, p2, *self.pts[p1][1:3])
                seg_ends[(i, side)] = (pts[0][1], pts[-1][1])
        # the ends of the lanes: through the junction centre, or round the dead end
        for i, (a, b) in enumerate(SEGS):
            for node, which in ((a, 0), (b, 1)):
                p_pos = seg_ends[(i, 1)][which]
                p_neg = seg_ends[(i, -1)][which]
                if self.junction(node):
                    self.edge(p_pos, centre[node], *self.pts[p_pos][1:3])
                    self.edge(p_neg, centre[node], *self.pts[p_neg][1:3])
                else:
                    self.edge(p_pos, p_neg, *self.pts[p_pos][1:3])
        # the HQ's door point joins the end of the lane beside it
        for b in self.buildings:
            if b['kind'] == 'hq':
                x, y = NODES[HQ_NODE]
                best = min(range(len(self.pts)), key=lambda k: (self.pts[k][1] - self.pts[b['door']][1]) ** 2 + (self.pts[k][2] - self.pts[b['door']][2]) ** 2
                           if self.pts[k][0] == 'STREET_POINT' else 1e9)
                self.edge(b['door'], best, *self.pts[best][1:3])


# ---------------------------------------------------------------------------------------------------------------------------------
def building_text(b, flats):
    out = []
    F, f, w = b['F'], b['f'], b['width']
    h = heading_for_facing(f)
    if b['kind'] == 'flat':
        dx = rot(h, (1, 0))
        pos = (F[0] - dx[0] * w / 2.0, F[1] - dx[1] * w / 2.0)
        body = b.get('body') or random.choice(flats[w])
        out += ['   flat_building "tb0:random_DNARoot" [', '    pos [ %s %s 0 ]' % (num(pos[0]), num(pos[1])), '    nhpr [ %s 0 0 ]' % h, '    width [ %d ]' % w]
        out += ['    ' + ln.lstrip() if False else ln for ln in body]
        out += ['   ]']
        return out
    if b['kind'] == 'hq':
        out += ['   landmark_building "tb%d:toon_landmark_%s_DNARoot" [' % (HQ_BLOCK, HQ_MODEL), '    code [ "toon_landmark_%s" ]' % HQ_MODEL,
                '    building_type [ "hq" ]', '    title [ "Toon HQ" ]', '    pos [ %s %s 0 ]' % (num(F[0]), num(F[1])), '    nhpr [ %s 0 0 ]' % h,
                '    scale [ %g %g %g ]' % ((HQ_SCALE,) * 3), '   ]']
        return out
    names = b['names']
    two = len(names) == 2
    out += ['   landmark_building "tb%d:toon_landmark_%s_DNARoot" [' % (b['block'], b['model']), '    code [ "toon_landmark_%s" ]' % b['model'],
            '    title [ "%s" ]' % ' '.join(names), '    pos [ %s %s 0 ]' % (num(F[0]), num(F[1])), '    nhpr [ %s 0 0 ]' % h,
            '    scale [ %g %g %g ]' % ((b['scale'],) * 3), '    door [', '     code [ "door_double_wood_ur" ]', '     color [ %s ]' % DOOR_COLOR, '    ]',
            '    sign [', '     code [ "DD_sign1" ]', '     pos [ 0 0 -2.74 ]', '     nhpr [ 0 0 0 ]']
    ys = (0.42, -0.55) if two else (0.0,)
    sc = 0.85 if two else 1.1
    for txt, y in zip(names, ys):
        out += ['     baseline [', '      code [ "TT_Comedy" ]', '      color [ %s ]' % SIGN_INK, '      pos [ 0 0 %g ]' % y, '      scale [ %g 1 %g ]' % (sc, sc),
                '      kern [ 0.02 ]', '      flags [ "b" ]'] + text_blocks(txt, 6) + ['     ]']
    out += ['    ]', '   ]']
    return out


def street_text(p):
    return ['   street "%s_DNARoot" [' % p[0], '    code [ "%s" ]' % p[0], '    pos [ %s %s 0 ]' % (num(p[1]), num(p[2])), '    nhpr [ %s 0 0 ]' % p[3]] + \
           ['    ' + t for t in TEXTURES] + ['   ]']


def prop_text(c):
    code, x, y, h, sc = c
    out = ['   prop "%s_DNARoot" [' % code, '    code [ "%s" ]' % code, '    pos [ %s %s 0 ]' % (num(x), num(y)), '    nhpr [ %s 0 0 ]' % num(h)]
    if sc != 1.0:
        out.append('    scale [ %s %s %s ]' % ((num(sc),) * 3))
    return out + ['   ]']


def tunnel_text(raw, x, y):
    """Oak Street's tunnel back to the playground, moved to our road's end, with our words on the sign."""
    for i, ln in enumerate(raw):
        if 'prop "linktunnel_dg_5000_DNARoot"' in ln:
            end = block_end(raw, i)
            seg = raw[i:end + 1]
            break
    seg = [s.replace('linktunnel_dg_5000_DNARoot', 'linktunnel_oz_6000_DNARoot') for s in seg]
    seg = [('    pos [ %s %s 0 ]' % (num(x), num(y))) if s.strip().startswith('pos [') and s.startswith('    pos') else s for s in seg]
    bl = [k for k, s in enumerate(seg) if s.strip() == 'baseline [']
    b2 = bl[1]
    b2end = block_end(seg, b2)
    k = b2 + 1
    head = []
    while not seg[k].lstrip().startswith('text ['):
        head.append(seg[k])
        k += 1
    indent = len(seg[k]) - len(seg[k].lstrip())
    return seg[:b2 + 1] + head + text_blocks('ACORN ACRES', indent) + seg[b2end:]


def main():
    raw = read(os.path.join(SRC, 'phase_8/dna/daisys_garden_5300.dna'))
    flats = harvest_flats(raw)
    for w in (10, 15, 20, 25):
        assert flats.get(w), ('no flat bodies of width', w)
    st = Street(flats)
    st.roads()
    st.plates_around()
    st.lots()
    st.add_boxes()
    st.dressing()
    st.paths()

    # ---- zones (visibility groups) ----
    def zone_of(x, y):
        return (int(math.floor(x / ZONE_CELL)), int(math.floor(y / ZONE_CELL)))

    elems = {}      # zone key -> dict of lists

    def put(kind, x, y, item):
        elems.setdefault(zone_of(x, y), {}).setdefault(kind, []).append(item)

    for p in st.pieces:
        put('streets', p[1] + 20, p[2] + 20, street_text(p))
    for pl in st.plates:
        put('streets', pl[0] + pl[2] / 2.0, pl[1] + pl[2] / 2.0, street_text(('street_sidewalk_%dx%d' % (pl[2], pl[2]), pl[0], pl[1], 0)))
    for b in st.buildings:
        put('buildings', b['F'][0], b['F'][1], building_text(b, flats))
    for c in st.props:
        put('props', c[1], c[2], prop_text(c))
    for a, b, x, y in st.edges:
        put('edges', x, y, 'suit_edge [ %d %d ]' % (a, b))
    # make sure the zone of the first road piece (where the tunnel is) is the first
    start = NODES[TUNNEL_NODE]
    first_key = zone_of(start[0] + 40, start[1])
    keys = sorted(elems, key=lambda k: (0 if k == first_key else 1, k))
    zid = {k: 6101 + i for i, k in enumerate(keys)}
    # battle cell: a point on the road's centre line near the middle of the zone
    def road_points():
        pts = []
        for a, b in SEGS:
            ax, ay = NODES[a]
            bx, by = NODES[b]
            n = int(max(abs(bx - ax), abs(by - ay)) // 10)
            for k in range(n + 1):
                pts.append((ax + (bx - ax) * k / max(n, 1), ay + (by - ay) * k / max(n, 1)))
        return pts
    rp = road_points()
    tunnel = tunnel_text(raw, start[0], start[1] - 20)
    tunnel_zone = zid[first_key]
    elems[first_key].setdefault('props', []).append(tunnel)
    elems[first_key]['props'].append(['   prop "prop_tt_m_ara_gen_tunnelAheadSign_DNARoot" [', '    code [ "prop_tt_m_ara_gen_tunnelAheadSign" ]',
                                      '    pos [ %s %s 0 ]' % (num(start[0] + 12), num(start[1] - 16)), '    nhpr [ 120 0 0 ]', '   ]'])

    lines = ['store_suit_point [ %d, %s, %s %s 0%s ]' % (i, t, num(x), num(y), (', %d' % blk) if t == 'FRONT_DOOR_POINT' else '')
             for i, (t, x, y, blk) in enumerate(st.pts)]
    lines += ['group "daisysGarden" [', ' visgroup "6100" [', '  vis [   "6100"   ]', '  group "streets" [', '  ]', '  group "buildings" [', '  ]', '  group "props" [', '  ]', ' ]']
    for k in keys:
        mine = [zid[o] for o in keys if abs(o[0] - k[0]) <= 1 and abs(o[1] - k[1]) <= 1]
        lines += [' visgroup "%d" [' % zid[k], '  vis [   %s   ]' % '   '.join('"%d"' % z for z in sorted(mine))]
        lines += ['  ' + e for e in elems[k].get('edges', [])]
        cx, cy = (k[0] + 0.5) * ZONE_CELL, (k[1] + 0.5) * ZONE_CELL
        bx, by = min(rp, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        lines += ['  battle_cell [ 20 20 %s %s -0.5 ]' % (num(bx), num(by))]
        for grp in ('streets', 'buildings', 'props'):
            lines += ['  group "%s" [' % grp]
            for item in elems[k].get(grp, []):
                lines += item
            lines += ['  ]']
        lines += [' ]']
    lines += [']']
    with open(os.path.join(OUT, 'outdoor_zone_6100.dna'), 'w', newline='') as f:
        f.write('\n'.join(lines))
    print('zones', len(keys), 'first', tunnel_zone, 'pieces', len(st.pieces), 'plates', len(st.plates), 'buildings', len(st.buildings),
          'shops', sum(1 for b in st.buildings if b['kind'] == 'shop'), 'points', len(st.pts), 'edges', len(st.edges))
    return tunnel_zone


if __name__ == '__main__':
    z = main()
    open(os.path.join(OUT, 'first_zone.txt'), 'w').write(str(z))
