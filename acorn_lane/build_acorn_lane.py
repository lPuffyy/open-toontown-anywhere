"""Builds Acorn Lane, a street off Acorn Acres (the Outdoor Zone), out of Garden Grove's Oak Street.

Reads the game's own DNA text files (extracted from the phase_6 / phase_8 packs into SRC) and writes:
  outdoor_zone_6100.dna   the street: Oak Street re-zoned to 6100, tunnels re-pointed, buildings recoloured
  storage_OZ_town.dna     the models the street needs (Garden Grove's two storage files joined)
  outdoor_zone_sz.dna     Acorn Acres' own layout with a new tunnel to the street added

Usage: python build_acorn_lane.py <extracted dna folder> <output folder>
"""
import hashlib
import os
import re
import sys

SRC = sys.argv[1]
OUT = sys.argv[2]
os.makedirs(OUT, exist_ok=True)

# where the tunnel to the street stands in Acorn Acres: (x, y, z, heading). Move it if it floats or sits in a wall.
OZ_TUNNEL = (40.0, 120.0, 0.5, 200.0)

# the street's buildings: wall colours drawn from a rustic palette (acorn browns, wheat, leaf greens, clay)
PALETTE = [
    (0.87, 0.69, 0.42), (0.75, 0.50, 0.30), (0.55, 0.75, 0.40), (0.96, 0.84, 0.55),
    (0.80, 0.45, 0.30), (0.62, 0.85, 0.50), (0.90, 0.62, 0.35), (0.70, 0.60, 0.40),
    (0.45, 0.65, 0.35), (0.98, 0.90, 0.70),
]
WALL_SWAP = {'wall_sm_brick_pink_ur': 'wall_lg_brick_ur',
             # no daisy-shaped windows or flower boxes: plain windows and wooden window boxes
             'window_flower_porthole_ur': 'window_porthole_ur', 'window_flower_porthole_ul': 'window_porthole_ul',
             'window_sm_pointed_DG_ur': 'window_sm_pointed_ur', 'window_sm_pointed_DG_ul': 'window_sm_pointed_ul',
             'window_md_curved_DG_ur': 'window_md_curved_ur', 'window_md_curved_DG_ul': 'window_md_curved_ul',
             'prop_daisys_flowerbox_yellow': 'prop_window_flowerbox_wood', 'prop_daisys_flowerbox_pink': 'prop_window_flowerbox_wood'}   # a pink brick wall would not take a green or brown colour well


def read(path):
    with open(path, newline='') as f:
        return f.read().replace('\r\n', '\n').split('\n')


def block_end(lines, start):
    """Index of the line that closes the block opened on lines[start] (counting [ and ] outside quotes)."""
    depth = 0
    for i in range(start, len(lines)):
        s = re.sub(r'"[^"]*"', '""', lines[i])
        depth += s.count('[') - s.count(']')
        if depth == 0 and i >= start:
            return i
    raise ValueError('unbalanced block at line %d' % start)


def remove_block(lines, marker):
    for i, ln in enumerate(lines):
        if marker in ln and ln.rstrip().endswith('['):
            end = block_end(lines, i)
            return lines[:i] + lines[end + 1:]
    raise ValueError(marker)


def pick(color):
    h = int(hashlib.md5(' '.join(color).encode()).hexdigest(), 16)
    return PALETTE[h % len(PALETTE)]


def recolour(lines):
    stack = []
    out = []
    for ln in lines:
        raw = re.sub(r'"[^"]*"', '""', ln)
        opens, closes = raw.count('['), raw.count(']')
        st = ln.strip()
        m = re.match(r'color \[ ([-\d.e]+) ([-\d.e]+) ([-\d.e]+) ([-\d.e]+) \]$', st)
        if m and opens == closes:
            names = [s.split(' ')[0] for s in stack]
            if ('wall' in names or 'cornice' in names) and 'windows' not in names and 'sign' not in names:
                r, g, b = pick(m.groups()[:3])
                ln = ln[:len(ln) - len(ln.lstrip())] + 'color [ %g %g %g 1 ]' % (r, g, b)
        elif opens > closes:
            stack.append(st)
        elif closes > opens:
            for _ in range(closes - opens):
                if stack:
                    stack.pop()
        for old, new in WALL_SWAP.items():
            ln = ln.replace('"%s"' % old, '"%s"' % new)
        out.append(ln)
    return out


def text_blocks(word, indent):
    pad = ' ' * indent
    out = []
    for ch in word:
        out += [pad + 'text [', pad + ' letters [ "%s" ]' % ch, pad + ']']
    return out



# ---- the shops: new models, signs and names -----------------------------------------------------------------------------------
# block number -> (model, scale, (line 1, line 2)).  Garden Grove's flower-pot houses are replaced by Donald's Dock's wooden barns and cabins
# and Toontown Central's warm green and yellow houses, scaled up to fill the same lots.
SHOPS = {
    15: ('DD_A1', 1.31, ('Nutty Squirrel', 'Cafe')),
    30: ('TT_A3', 1.31, ('Chestnut', 'Roasters')),
    37: ('DD_A2', 1.31, ('Woodpecker', 'Plumbing')),
    35: ('DD_A2', 1.31, ('Squirrel Away', 'Savings')),
    17: ('TT_A2', 1.31, ('Pine Cone', 'Pillows')),
    21: ('DD_A1', 1.31, ('Oak & Awe', 'Antiques')),
    26: ('DD_A2', 1.31, ('Bark Avenue', 'Pet Spa')),
    27: ('DD_B1', 1.05, ('Sap Happy', 'Syrup Co.')),
    9: ('DD_B2', 1.05, ('Twig & Berry', 'Tailors')),
    4: ('TT_B2', 1.05, ('Branch Out', 'Bank')),
    36: ('DD_C1', 1.36, ('Hollow Log', 'Hotel')),
    5: ('TT_C1', 1.36, ('Leaf It To Us', 'Landscaping')),
    10: ('DD_C1', 1.36, ('Seedling', 'Day Care')),
    33: ('DD_A2', 1.4, ('Mighty Oaks', 'Lumber')),
    28: ('TT_A3', 1.4, ('Timber!', 'Furniture')),
    19: ('DD_A1', 1.4, ('Acorn Squash', 'Gym')),
    11: ('TT_A2', 1.4, ('Nutcracker', 'Dental')),
}
HQ_BLOCK, HQ_MODEL, HQ_SCALE = 2, 'hqTT', 1.12
SIGN_INK = '0.35 0.18 0.08 1'
DOOR_COLOR = '0.62 0.42 0.25 1'


def sign_block(lines_text):
    two = len(lines_text) == 2
    out = ['    sign [', '     code [ "DD_sign1" ]', '     pos [ 0 0 -2.74 ]', '     nhpr [ 0 0 0 ]']
    ys = (0.42, -0.55) if two else (0.0,)
    sc = 0.85 if two else 1.1
    for txt, y in zip(lines_text, ys):
        out += ['     baseline [', '      code [ "TT_Comedy" ]', '      color [ %s ]' % SIGN_INK, '      pos [ 0 0 %g ]' % y,
                '      scale [ %g 1 %g ]' % (sc, sc), '      kern [ 0.02 ]', '      flags [ "b" ]'] + text_blocks(txt, 6) + ['     ]']
    return out + ['    ]']


def transform_landmarks(lines):
    out, i = [], 0
    done = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r'(\s*)landmark_building "tb(\d+):toon_landmark_[A-Za-z0-9_]*_DNARoot" \[$', ln)
        if not m:
            out.append(ln)
            i += 1
            continue
        end = block_end(lines, i)
        seg = lines[i:end + 1]
        n = int(m.group(2))
        pos = next(s for s in seg if s.strip().startswith('pos ['))
        nhpr = next(s for s in seg if s.strip().startswith('nhpr ['))
        if n == HQ_BLOCK:
            model, scale, title = HQ_MODEL, HQ_SCALE, 'Toon HQ'
            new = ['   landmark_building "tb%d:toon_landmark_%s_DNARoot" [' % (n, model), '    code [ "toon_landmark_%s" ]' % model,
                   '    building_type [ "hq" ]', '    title [ "Toon HQ" ]', pos.replace('   ', '   ', 1), nhpr, '    scale [ %g %g %g ]' % (scale, scale, scale), '   ]']
        else:
            model, scale, lt = SHOPS[n]
            new = (['   landmark_building "tb%d:toon_landmark_%s_DNARoot" [' % (n, model), '    code [ "toon_landmark_%s" ]' % model,
                    '    title [ "%s" ]' % ' '.join(lt), pos, nhpr, '    scale [ %g %g %g ]' % (scale, scale, scale),
                    '    door [', '     code [ "door_double_wood_ur" ]', '     color [ %s ]' % DOOR_COLOR, '    ]'] + sign_block(lt) + ['   ]'])
        out += new
        done += 1
        i = end + 1
    assert done == len(SHOPS) + 1, done
    return out


def make_street():
    lines = read(os.path.join(SRC, 'phase_8/dna/daisys_garden_5300.dna'))
    lines = remove_block(lines, 'prop "linktunnel_sellhq_11000_DNARoot"')       # no way down to Sellbot HQ from here
    text = '\n'.join(lines)
    text = text.replace('linktunnel_dg_5000_DNARoot', 'linktunnel_oz_6000_DNARoot')
    text = re.sub(r'(visgroup|vis) \[?\s*"53(\d\d)"', lambda m: m.group(0).replace('"53', '"61'), text)
    lines = text.split('\n')
    fixed = []
    for ln in lines:
        if ln.strip().startswith('vis ['):
            ln = re.sub(r'"53(\d\d)"', r'"61\1"', ln)
        fixed.append(ln)
    lines = fixed
    lines = transform_landmarks(lines)
    lines = recolour(lines)
    # new words on the tunnel back to the playground
    lines = rewrite_tunnel_sign(lines)
    return '\n'.join(lines)


def rewrite_tunnel_sign(lines):
    for i, ln in enumerate(lines):
        if 'linktunnel_oz_6000_DNARoot' in ln:
            end = block_end(lines, i)
            break
    seg = lines[i:end + 1]
    # find the second baseline and rebuild its text
    bl = [k for k, s in enumerate(seg) if s.strip() == 'baseline [']
    if len(bl) < 2:
        return lines
    b2 = bl[1]
    b2end = block_end(seg, b2)
    head = []
    k = b2 + 1
    while not seg[k].lstrip().startswith('text ['):
        head.append(seg[k])
        k += 1
    indent = len(seg[k]) - len(seg[k].lstrip())
    new = seg[:b2 + 1] + head + text_blocks('ACORN ACRES', indent) + seg[b2end:]
    return lines[:i] + new + lines[end + 1:]


def make_storage():
    parts = [read(os.path.join(SRC, 'phase_8/dna/storage_DG.dna')), read(os.path.join(SRC, 'phase_8/dna/storage_DG_town.dna'))]
    text = chr(10).join(chr(10).join(p) for p in parts)
    text += """

// the shops: Donald's Dock's wooden buildings, doors and signs, and Toontown Central's warm houses and Toon HQ
hood_model "phase_6/models/modules/DD_doors_practical" [
	store_node [ "door_double" "door_double_wood_ur"  ]
	store_node [ "door_double" "door_double_wood_ul"  ]
	]
hood_model "phase_6/models/modules/DD_A1" [
	store_node [ "toon_landmark" "toon_landmark_DD_A1" "DD_A1"  ]
	]
hood_model "phase_6/models/modules/DD_A2" [
	store_node [ "toon_landmark" "toon_landmark_DD_A2" "DD_A2"  ]
	]
hood_model "phase_6/models/modules/DD_B1" [
	store_node [ "toon_landmark" "toon_landmark_DD_B1" "DD_B1"  ]
	]
hood_model "phase_6/models/modules/DD_B2" [
	store_node [ "toon_landmark" "toon_landmark_DD_B2" "DD_B2"  ]
	]
hood_model "phase_6/models/modules/DD_C1" [
	store_node [ "toon_landmark" "toon_landmark_DD_C1" "DD_C1"  ]
	]
hood_model "phase_6/models/props/signs_DD" [
	store_node [ "sign" "DD_sign1" ]
	store_node [ "sign" "DD_sign2" ]
	store_node [ "sign" "DD_sign3" ]
	]
store_font [ "font" "TT_Comedy" "phase_3/models/fonts/Comedy" ]
place_model "phase_5/models/modules/TT_A2" [
	store_node [ "toon_landmark" "toon_landmark_TT_A2" "TT_A2"  ]
	]
place_model "phase_5/models/modules/TT_A3" [
	store_node [ "toon_landmark" "toon_landmark_TT_A3" "TT_A3"  ]
	]
place_model "phase_5/models/modules/TT_B2" [
	store_node [ "toon_landmark" "toon_landmark_TT_B2" "TT_B2"  ]
	]
place_model "phase_5/models/modules/TT_C1" [
	store_node [ "toon_landmark" "toon_landmark_TT_C1" "TT_C1"  ]
	]
hood_model "phase_3.5/models/modules/hqTT" [
	store_node [ "toon_landmark" "toon_landmark_hqTT" "" ]
	]
"""
    return text


def make_sz():
    lines = read(os.path.join(SRC, 'phase_6/dna/outdoor_zone_sz.dna'))
    x, y, z, h = OZ_TUNNEL
    block = ['   prop "linktunnel_oz_6101_DNARoot" [',
             '    code [ "prop_outdoor_zone_entrance" ]',
             '    pos [ %g %g %g ]' % (x, y, z),
             '    nhpr [ %g 0 0 ]' % h,
             '    sign [',
             '     code [ "DD_sign2" ]',
             '     pos [ 0 0 0 ]',
             '     nhpr [ 0 0 -3.0 ]',
             '     scale [ 1.85 1 1.35 ]',
             '     baseline [',
             '      code [ "TT_Comedy" ]',
             '      color [ 0.439216 0.247059 0.184314 1 ]',
             '      pos [ 0 0 -0.2 ]',
             '      scale [ 1.2 1 1.4 ]',
             '      wiggle [ 5 ]',
             '      stumble [ 0.1 ]'] + text_blocks('Acorn Lane', 6) + ['     ]', '    ]', '   ]']
    for i, ln in enumerate(lines):
        if 'prop "linktunnel_dd_1000_DNARoot"' in ln:
            return '\n'.join(lines[:i] + block + lines[i:])
    raise ValueError('no tunnel to anchor on')


NL = chr(10)
titles = NL.join([
    '# Acorn Lane (6100): the shops have their own names (the interior zone is 6600 + the building block)',
    'ACORN_LANE_SHOPS = {%s}' % ', '.join('%d: %r' % (b, ' '.join(v[2])) for b, v in sorted(SHOPS.items())),
    'for _block, _name in ACORN_LANE_SHOPS.items():',
    "    zone2TitleDict[6600 + _block] = (_name, '')", ''])
with open(os.path.join(OUT, 'titles_block.txt'), 'w') as f:
    f.write(titles)
for name, data in (('outdoor_zone_6100.dna', make_street()), ('storage_OZ_town.dna', make_storage()), ('outdoor_zone_sz.dna', make_sz())):
    with open(os.path.join(OUT, name), 'w', newline='') as f:
        f.write(data)
    print(name, len(data))
