"""One new IEEE-39 test. Every scheduled line operation is on the excluded branch."""
import sys
from simulators import trajectory_shift as gen
p = gen.p
OUT = p.ROOT/"reproducibility/edge_shift"
WORK = p.ROOT/"output/edge_shift"
BLOCKS = PAIRS = 36
HELD = 'LINE8-9'
LOCK,DRAW,SEAL = (OUT/f for f in ("protocol.json","draw.json","seal.json"))


def extra(records):
    return next(r for r in records if r["family"]=="switch"),gen.focus(records)[1]


def challenge(plans):
    rows,values = [],[]
    for b,records,_,_ in plans:
        for r in extra(records):
            file = WORK/"joint"/f'{b}_{r["family"]}'
            stats = p.base.read(file.with_suffix(".json"))
            assert stats["data"]==p.base.digest(file.with_suffix(".npy"))
            rows.append(dict(r,**stats))
            values.append(p.np.load(file.with_suffix(".npy"),allow_pickle=False))
    rng = p.np.random.default_rng(p.np.random.SeedSequence([p.base.read(DRAW)["seed"],39]))
    order = rng.permutation(len(rows))
    dest = WORK/"challenge"
    dest.mkdir(exist_ok=True)
    p.np.save(dest/"pmu.npy",p.np.stack(values)[order],allow_pickle=False)
    p.blind_panel._atomic_json(dest/"labels.json",dict(rows=[rows[i] for i in order],
                                                       parameters=[r[-1] for r in plans]))
    path = OUT/"challenge.zip"
    files = {k:p.base.digest(dest/k) for k in ("labels.json","pmu.npy")}
    if not path.exists():
        with p.zipfile.ZipFile(path,"x",compression=p.zipfile.ZIP_DEFLATED) as z:
            for k in files:
                z.write(dest/k,k)
    with p.zipfile.ZipFile(path) as z:
        assert all(p.hashlib.sha256(z.read(k)).hexdigest()==v for k,v in files.items())
    return dict(rows=len(rows),tds=2*PAIRS-BLOCKS,reused=BLOCKS,archive=p.base.digest(path),files=files)


def draw(workers):
    if SEAL.exists():
        raise ValueError("sealed")
    for k,v in p.base.read(LOCK)["source"].items():
        if p.base.digest(p.ROOT/k)!=v:
            raise ValueError(k)
    if not DRAW.exists():
        p.base.write(DRAW,dict(lock=p.base.digest(LOCK),seed=p.secrets.randbits(62)))
    d = p.base.read(DRAW)
    assert d["lock"]==p.base.digest(LOCK)
    plans = list(p.tasks(d["seed"]))
    branch, = [k for k in p.catalog()["lines"] if k["source"]==HELD]
    for _,records,_,_ in plans:
        for r in records:
            for e in r["truth"]:
                if e["code"]==2:
                    e.update(source=HELD,a=branch["a"],b=branch["b"],line=branch["idx"])
    dest = WORK/"joint"
    dest.mkdir(parents=True,exist_ok=True)
    jobs = []
    for b,records,_,theta in plans:
        selected = records+[extra(records)[1]]
        jobs.extend((dest,"joint",theta,r) for r in selected)
    assert len(jobs)==360
    with p.ProcessPoolExecutor(max_workers=workers) as pool:
        for i,_ in enumerate(pool.map(p.execute,jobs),1):
            if i%12==0:
                print(i,len(jobs),flush=True)
    p.SIZES = {"joint":BLOCKS}
    arms = dict(joint=p.assemble("joint",plans),challenge=challenge(plans))
    p.base.write(SEAL,dict(lock=d["lock"],draw=p.base.digest(DRAW),arms=arms))


if __name__ in ("__main__","__mp_main__"):
    p.OUT,p.WORK,p.LOCK,p.DRAW = OUT,WORK,LOCK,DRAW
    p.SIZES = {"joint":PAIRS}
    if __name__=="__main__":
        draw(int(sys.argv[1]))
