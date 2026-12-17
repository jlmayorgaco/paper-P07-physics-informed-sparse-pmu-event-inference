"""One combined-plant panel plus a separate, paired generator-39 challenge."""
import sys
from simulators import plant_shift as p

OUT = p.ROOT/"reproducibility/trajectory_shift"
WORK = p.ROOT/"output/trajectory_shift"
BLOCKS = 36
LOCK,DRAW,SEAL = (OUT/f for f in ("protocol.json","draw.json","seal.json"))


def focus(records):
    # Preserve times, strength, noise, line schedule and plant. Reuse existing BUS39 rows.
    other = next(r for r in records if r["family"]=="other")
    pulse = dict(other["truth"][0],bus=39,source="BUS39")
    line = next(r for r in records if r["family"]=="switch")["truth"][0]
    solo = other if other["truth"]==[pulse] else dict(other,family="solo39",truth=[pulse])
    return [solo,dict(other,family="line39",truth=[line,pulse])]


def challenge(plans):
    rows,values = [],[]
    for b,records,_,_ in plans:
        solo,line = focus(records)
        for r in (solo,line):
            file = WORK/"joint"/f'{b}_{r["family"]}'
            stats = p.base.read(file.with_suffix(".json"))
            assert stats["data"]==p.base.digest(file.with_suffix(".npy"))
            a = p.np.load(file.with_suffix(".npy"),allow_pickle=False)
            rows.append(dict(r,**stats,family_id="alone" if r==solo else "after_line"))
            values.append(a)
            if r==solo:
                e = solo["truth"][0]
                v = a.copy()
                v[e["onset"]:e["end"],7] = 0.
                rows.append(dict(block=b,family="mixed39",family_id="loss39",
                                 truth=[dict(e,code=6,pmu="PMU39")]))
                values.append(v)
    rng = p.np.random.default_rng(p.np.random.SeedSequence([p.base.read(DRAW)["seed"],39]))
    order = rng.permutation(len(rows))
    dest = WORK/"challenge"
    dest.mkdir(exist_ok=True)
    p.np.save(dest/"pmu.npy",p.np.stack(values)[order],allow_pickle=False)
    p.blind_panel._atomic_json(dest/"labels.json",dict(rows=[rows[i] for i in order]))
    path = OUT/"challenge.zip"
    files = {k:p.base.digest(dest/k) for k in ("labels.json","pmu.npy")}
    if not path.exists():
        with p.zipfile.ZipFile(path,"x",compression=p.zipfile.ZIP_DEFLATED) as z:
            for k in files:
                z.write(dest/k,k)
    with p.zipfile.ZipFile(path) as z:
        assert all(p.hashlib.sha256(z.read(k)).hexdigest()==v for k,v in files.items())
    return dict(rows=len(rows),tds=66,reused=6,archive=p.base.digest(path),files=files)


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
    dest = WORK/"joint"
    dest.mkdir(parents=True,exist_ok=True)
    jobs = []
    for _,records,_,theta in plans:
        extra = [r for r in focus(records) if r["family"]!="other"]
        jobs.extend((dest,"joint",theta,r) for r in records+extra)
    assert len(jobs)==390
    with p.ProcessPoolExecutor(max_workers=workers) as pool:
        for i,_ in enumerate(pool.map(p.execute,jobs),1):
            if i%15==0:
                print(i,len(jobs),flush=True)
    arms = dict(joint=p.assemble("joint",plans),challenge=challenge(plans))
    p.base.write(SEAL,dict(lock=d["lock"],draw=p.base.digest(DRAW),arms=arms))


if __name__ in ("__main__","__mp_main__"):
    p.OUT,p.WORK,p.LOCK,p.DRAW = OUT,WORK,LOCK,DRAW
    p.SIZES = {"joint":BLOCKS}
    if __name__=="__main__":
        draw(int(sys.argv[1]))
