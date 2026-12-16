"""BUS36 out of fitting and calibration. Run freeze, draw, predict, grade separately."""
import sys
from cli.transfer_panel import OUT, WORK, LOCK, DRAW, SEAL, BLOCKS, base, draw, np
from cli import boundary_trial as ref, transfer_graph as graph
from cli.paired_read import load
from cli.paired_controls import torch
from models import transfer_36 as model, paired_boundaries as pb

PRED = OUT/"calls.json"
RESULT = OUT/"results.json"
METHODS = ("old","harmonic","fixed","adapt","profile",*ref.ARMS,"joint","direct")
SOURCES = ["cli/transfer_trial.py","cli/transfer_graph.py","cli/transfer_panel.py",
           "cli/transfer_export.py","models/transfer_36.py","cli/paired_read.py"]


def files():
    paths = [base.ROOT/p for p in SOURCES]+[OUT/p for p in ("joint.npz","equilibria.npz","export.json")]
    paths += [ref.LOCK,ref.OUT/"test.zip"]
    return {p.relative_to(base.ROOT).as_posix():base.digest(p) for p in paths}


def audit(cal):
    sites = {}
    total = 0
    for _,truth in ref.development(cal):
        total += 1
        for e in truth:
            if e.get("source")=="BUS36" or 36 in (e.get("bus"),e.get("a"),e.get("b")):
                raise ValueError("held site in fit")
            sites.setdefault(e["code"],set()).add(e["source"])
    return dict(records=total,sites={k:sorted(s) for k,s in sites.items()})


def banks():
    old,_ = load()
    eq = dict(np.load(OUT/"equilibria.npz",allow_pickle=False))
    obs = model.dictionary(eq)
    fixed = model.physical(old,obs,(2,0.))
    return old,model.harmonic(old,graph.EDGES),fixed,eq,obs


def physical(a,readers):
    old,harmonic,fixed,eq,obs = readers
    point = model.operating_point(a,eq)
    adapt = model.physical(old,obs,point)
    packs = {n:pb.scores(a,b) for n,b in zip(("old","harmonic","fixed","adapt"),
                                             (old,harmonic,fixed,adapt),strict=True)}
    return adapt,packs,float(eq["load"][point[0]]+.03*point[1])


def freeze():
    if DRAW.exists() or WORK.exists() or LOCK.exists():
        raise ValueError("freeze must precede draw")
    parent = ref.check()
    fit,cal = audit(False),audit(True)
    readers = banks()
    train = []
    net = graph.network()
    for a,truth in ref.development(True):
        _,packs,_ = physical(a,readers)
        raw = {k:pb.propose(pack) for k,pack in packs.items()}
        raw["joint"] = ref.decode(graph.scores(net,a)[0])
        train.append(((None,raw,None),truth))
    cuts = {k:parent["cuts"][k] for k in ref.ARMS}
    cuts["old"] = parent["cuts"]["paired"]
    for k in ("harmonic","fixed","adapt","joint"):
        cuts[k] = ref.cutoffs(train,k)
        print(k,cuts[k],flush=True)
    base.write(LOCK,dict(files=files(),fit=fit,calibration=cal,cuts=cuts,blocks=BLOCKS,methods=METHODS,
        design="24 independent load-noise blocks. Each contains quiet, line alone, isolated BUS35 and BUS36, "
        "paired 35 and 36 following LINE7-8 or LINE21-22, one rotating other withheld generator, load, fault. "
        "Four views per block add a loss, a bias or a simultaneous dropout to each isolated pulse. "
        "Secondary suppress PMU29 from start for the nine original records. No replacement. "
        "Same plant equations at five equilibria are known. BUS36 absent from fitting and calibration, "
        "previously studied elsewhere. Unknown times. All ten machines compete except old three-site control.",
        scoring="One-to-one +/-8 reports, exact class and all sites. Primary exact BUS36 per scheduled "
        "event (isolated, post-line, mixed), versus harmonic, GNN and ExtraTrees. "
        "Require positive lower endpoints for all three paired 95% percentile intervals and no more "
        "unmatched calls overall than each to claim a win. Report joint F1, detection, class, extras, "
        "35, rotating sites, all comparators and ablations regardless. Resample whole blocks 12000 times "
        "with fixed seed. Pointwise intervals conditional on training. Local graph control is NOT PI-MSA. "
        "All learned family controls except direct use the same conditioned DAE profile. "
        "Direct uses the local joint graph site head. RAW0001 is a previously inspected separate replay."))


def check():
    meta = base.read(LOCK)
    if meta["files"]!=files() or meta["blocks"]!=BLOCKS:
        raise ValueError("changed inputs")
    ref.check()
    return meta


def decide(a,readers,cuts,net=None,probs=None):
    bank,packs,level = physical(a,readers)
    out = {k:pb.output(p,pb.propose(p),cuts[k]) for k,p in packs.items()}
    pack = packs["adapt"]
    rerank = {"profile":out["adapt"]}
    if probs is not None:
        joint,local = graph.scores(net,a)
        for k,p in dict(probs,joint=joint).items():
            rerank[k] = pb.output(pack,ref.decode(p),cuts[k])
        out["direct"] = graph.locate(rerank["joint"],local)
    # Share a profile evaluation for coincident proposals without sharing labels.
    unique = {tuple(sorted(e.items())):e for seq in rerank.values() for e in seq}
    ranked = dict(zip(unique,model.profile(a,bank,pack,list(unique.values())),strict=True))
    for k,seq in rerank.items():
        out[k] = [ranked[tuple(sorted(e.items()))] for e in seq]
    return out,level


def cutmap(meta):
    return {k:{int(c):t for c,t in v.items()} for k,v in meta["cuts"].items()}


def predict():
    meta = check()
    seal = base.read(SEAL)
    if seal["lock"]!=base.digest(LOCK) or seal["data"]!=base.digest(WORK/"pmu.npy"):
        raise ValueError("seal")
    cuts = cutmap(meta)
    readers,net = banks(),graph.network()
    arrays = np.load(WORK/"pmu.npy",allow_pickle=False)
    assert len(arrays)==seal["count"]
    doc = dict(lock=base.digest(LOCK),seal=base.digest(SEAL))
    for view in ("full","without29"):
        if view=="without29":
            arrays[:,:,pb.SITES.index(29),:] = 0.
        rows = []
        for a,p in zip(arrays,ref.learned(arrays),strict=True):
            calls,level = decide(a,readers,cuts,net,p)
            assert set(calls)==set(METHODS)
            rows.append(dict(calls=calls,level=level))
        doc[view] = rows
        print(view,len(rows),flush=True)
    base.write(PRED,doc)


def evaluate(labels,doc):
    assert len(labels)==BLOCKS*13 and len({(r["block"],r["family"]) for r in labels})==len(labels)
    result = {}
    for view in ("full","without29"):
        summary,blocks = {},{}
        keep = [(r,p) for r,p in zip(labels,doc[view],strict=True) if view=="full" or "parent" not in r]
        for method in METHODS:
            rows = []
            for r,p in keep:
                row = ref.score_one(r["truth"],p["calls"][method],r["block"])
                row["family"] = r["family"]
                rows.append(row)
            m = summary[method] = ref.summarize(rows)
            for name in ("covered_assets","exact_covered","exact_other"):
                m.pop(name)
            def counts(events):
                return [len(events),sum(bool(e["call"]) for e in events),
                        sum(e["code"]==e["call"].get("code") for e in events),sum(e["exact"] for e in events)]
            def pulses(group,site=None):
                return [e for row in group for e in row["events"]
                        if e["code"] in (3,6) and (site is None or e["i"]==site)]
            m["sites"] = {str(i):counts(pulses(rows,i)) for i in (35,36)}
            m["pulses"] = {f:counts(pulses([r for r in rows if r["family"]==f]))
                           for f in ("isolated35","isolated36","line35","line36","mixed35","mixed36","other")}
            m["other"] = {str(i):counts(pulses(rows,i)) for i in (30,31,33,34,37,39)}
            allblocks = []
            for b in range(BLOCKS):
                sel = [r for r in rows if r["block"]==b]
                n,hit,cls,exact = counts([e for r in sel for e in r["events"]])
                extra = sum(len(r["extra"]) for r in sel)
                a,_,_,x = counts(pulses(sel,36))
                assert a==(3 if view=="full" else 2) and n==(14 if view=="full" else 10)
                allblocks.append([x,a,2*exact,n+hit+extra,extra])
            blocks[method] = np.array(allblocks)
        ix = np.random.default_rng(361216).integers(BLOCKS,size=(12000,BLOCKS))
        def metric(name):
            u = blocks[name]
            w = np.vstack([u.sum(0),u[ix].sum(1)])
            return np.stack([w[:,0]/w[:,1],w[:,2]/w[:,3],w[:,4]],axis=1)
        contrasts = {}
        for arm in METHODS:
            d = metric("profile")-metric(arm)
            contrasts[arm] = dict(delta=d[0].tolist(),lo=np.percentile(d[1:],2.5,axis=0).tolist(),
                                  hi=np.percentile(d[1:],97.5,axis=0).tolist())
        win = all(contrasts[k]["lo"][0]>0 and contrasts[k]["delta"][2]<=0 for k in ("harmonic","gnn","trees"))
        result[view] = dict(summary=summary,contrasts=contrasts,passed=win,
            block_columns=["36 exact","36 events","2 exact","events + calls","extra"],
            blocks={k:v.tolist() for k,v in blocks.items()},
            load_mae=float(np.mean([abs(r["condition"]["load_scale"]-p["level"]) for r,p in keep if "parent" not in r])))
    return result


def grade():
    check()
    doc = base.read(PRED)
    if doc["lock"]!=base.digest(LOCK) or doc["seal"]!=base.digest(SEAL):
        raise ValueError("invalid predictions")
    if base.digest(WORK/"labels.json")!=base.read(SEAL)["labels"]:
        raise ValueError("invalid labels")
    result = evaluate(base.read(WORK/"labels.json"),doc)
    if not RESULT.exists():
        base.write(RESULT,result)
    assert base.read(RESULT)==result
    for view,m in result.items():
        print(view,m["passed"],m["load_mae"])
        for k,v in m["summary"].items():
            print(k,v["sites"],v["pulses"]["other"],v["exact"],v["extra"],round(v["f1_observed"],4))


if __name__=="__main__":
    task = sys.argv[1]
    if task!="draw":
        if ref.NoPlant.forbidden.intersection(sys.modules):
            raise RuntimeError("plant imported")
        sys.meta_path.insert(0,ref.NoPlant())
    torch.set_num_threads(4)
    with ref.threadpool_limits(limits=1,user_api="blas"):
        if task=="draw":
            check()
        {"freeze":freeze,"draw":draw,"predict":predict,"grade":grade}[task]()
