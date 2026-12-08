import sys, time, random
sys.path.insert(0, '.')
from otpy import dna as D, dnaparser as P
def run(label, path):
    st = D.DNAStorage(); top = D.DNAData(label); top.setDnaStorage(st)
    P.parse(open(path).read(), top, path)
    st.discoverContinuity()
    pts = [st.getSuitPointAtIndex(i) for i in range(st.getNumSuitPoints())]
    street = [p for p in pts if p.getPointType() == D.DNASuitPoint.STREETPOINT]
    random.seed(1)
    worst = 0
    t_all = time.time()
    n = 0
    for _ in range(12):
        a, b = random.sample(street, 2)
        t = time.time()
        r = st.getSuitPath(a, b, 40, 300)
        dt = time.time() - t
        worst = max(worst, dt); n += 1
        if time.time() - t_all > 60: break
    print(label, 'points', len(pts), 'tries', n, 'worst %.2fs' % worst, 'total %.1fs' % (time.time() - t_all))
S = "C:/Users/Colton/AppData/Local/Temp/claude/eb6f76378c2eff07/cc504295-c8d0-48ae-b2d8-740ac0c12b46/scratchpad/dna/phase_8/dna/daisys_garden_5300.dna"
run('oak', S)
run('acorn', 'acorn_lane/out3/outdoor_zone_6100.dna')
