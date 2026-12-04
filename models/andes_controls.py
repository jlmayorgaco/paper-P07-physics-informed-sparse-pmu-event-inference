"""Causal learned controls for the ANDES seven-family comparison.

Both readers use the same public ``predict(prefix)`` contract and the frozen
physical graph ranker for source localization.  Training inputs are development
TRAIN and CAL folders only; this module never opens blind or score artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

import numpy as np
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOT = Path(os.environ.get("P07_RUNTIME_ROOT",ROOT)).resolve()
sys.path.insert(0, str(RUNTIME_ROOT / "src"))
sys.path.insert(0, str(RUNTIME_ROOT / "src" / "bayes_v2"))
sys.path.insert(0, str(RUNTIME_ROOT / "src" / "experiments" / "second_family"))
from seven_trees import features_many

DATA = ROOT / "output/andes7_comparison/development"
OUT = ROOT / "models/weights/andes7"
CADENCE, FIRST, WINDOW = 3, 75, 45
PERSIST = 5
PMUS = (2, 5, 6, 10, 19, 22, 29, 39)
_NATIVE_OBSERVER = None
_THREAD_LIMIT = threadpool_limits(limits=1)


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _runtime_check(module):
    if os.environ.get("P07_RUNTIME_ROOT"):
        path=Path(module.__file__).resolve()
        if not path.is_relative_to(RUNTIME_ROOT):
            raise RuntimeError(f"runtime module escaped P07_RUNTIME_ROOT: {path}")


import seven_trees as _seven_trees_module
_runtime_check(_seven_trees_module)


def _read(folder):
    folder = Path(folder)
    x = np.load(folder / "pmu.npy", mmap_mode="r", allow_pickle=False)
    d = json.loads((folder / "design.json").read_text(encoding="utf-8"))
    if x.ndim != 4 or x.shape[1:] != (720, 8, 5) or len(x) != len(d):
        raise ValueError(f"unexpected development data at {folder}")
    return x, d


def _target(events, pub):
    active = [e for e in events if int(e["onset"]) <= pub and int(e["end"]) >= pub-44]
    return int(active[-1]["code"]) if len(active) == 1 else 0


def _examples(folder, stride=9):
    records, design = _read(folder)
    xs, ys, pmux, pmuy, locs = [], [], [], [], []
    for i, row in enumerate(design):
        events = row.get("truth", [])
        endpoints = np.arange(FIRST, 720, stride, dtype=np.int64)
        feats = features_many(records[i], endpoints+1)
        for j, pub in enumerate(endpoints):
            code = _target(events, int(pub))
            xs.append(feats[j]); ys.append(code)
            if code in (5, 6, 7):
                active = [e for e in events if int(e["onset"]) <= pub and int(e["end"]) >= pub-44]
                e = active[-1]
                pmux.append(feats[j]); pmuy.append(str(e.get("pmu", e.get("source", ""))))
                locs.append((int(code), str(e.get("source", ""))))
    return np.asarray(xs, np.float32), np.asarray(ys, np.int64), np.asarray(pmux, np.float32), np.asarray(pmuy), locs


def _event_threshold(probabilities, design, labels, thresholds=None):
    """Calibrate causal event declarations on CAL, with a seven-extra budget."""
    thresholds=np.linspace(.1,.95,35) if thresholds is None else thresholds
    budget=max(1,math.ceil(7*len(design)/555))
    labels=list(map(int,labels)); zero=labels.index(0)
    front=[]
    for threshold in thresholds:
        events=hits=extras=0
        for probs,row in zip(probabilities,design):
            truth=sorted(row.get("truth",[]),key=lambda e:(int(e["onset"]),int(e["code"])))
            events+=len(truth); used=set(); alarms=[]
            active={c:False for c in range(1,8)}; quiet={c:0 for c in range(1,8)}; run={c:0 for c in range(1,8)}
            for j,p in enumerate(probs):
                pub=FIRST+j*CADENCE
                nz=[(float(p[k]),labels[k]) for k in range(len(labels)) if labels[k]!=0]
                score,code=max(nz,default=(0.,0))
                for c in range(1,8):
                    cp=float(p[labels.index(c)]) if c in labels else 0.
                    if active[c]:
                        quiet[c]=quiet[c]+1 if cp<threshold*.5 else 0
                        if quiet[c]>=15: active[c]=False; quiet[c]=0
                    run[c]=run[c]+1 if c==code and score>=threshold and score>float(p[zero]) else 0
                if code and run[code]>=PERSIST and not active[code]:
                    alarms.append((code,pub));active[code]=True;run[code]=0
            for e in truth:
                code=int(e["code"]); onset=int(e["onset"])
                match=next((k for k,(c,pub) in enumerate(alarms) if k not in used and c==code and onset<=pub<=onset+45),None)
                if match is not None: used.add(match);hits+=1
            extras+=len(alarms)-len(used)
        front.append({"threshold":float(threshold),"events":events,"hits":hits,"extras":extras})
    feasible=[r for r in front if r["extras"]<=budget]
    selected=(max(feasible,key=lambda r:(r["hits"],-r["extras"],r["threshold"])) if feasible else
        {"threshold":1.000001,"events":front[0]["events"],"hits":0,"extras":0,"silent":True})
    return selected["threshold"],{"frontier":front,"selected":selected,"extra_budget":budget,
        "budget_rule":"ceil(7 * CAL record count / 555); event-wise false declarations",
        "feasible":bool(feasible),"selection":"best CAL event match under budget; silent if no feasible operating point",
        "cal_family_event_counts":{str(c):sum(1 for r in design for e in r.get("truth",[]) if int(e["code"])==c) for c in range(1,8)}}


def _tree_fit(train, cal):
    import joblib
    from sklearn.ensemble import ExtraTreesClassifier
    x, y, px, py, _ = _examples(train)
    if set(np.unique(y)) != set(range(8)):
        raise ValueError(f"TRAIN must represent classes 0..7, found {np.unique(y)}")
    if not set(str(p) for p in PMUS).issubset(set(str(v).removeprefix("PMU") for v in py)):
        # PMU names are validated after normalization below.
        names = {str(v).replace("PMU", "") for v in py}
        if not set(map(str, PMUS)).issubset(names): raise ValueError("TRAIN must include all eight PMU identities")
    family = ExtraTreesClassifier(n_estimators=500, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced_subsample", random_state=20261202, n_jobs=1).fit(x, y)
    pmu = ExtraTreesClassifier(n_estimators=300, min_samples_leaf=2, max_features="sqrt",
        class_weight="balanced_subsample", random_state=20261203, n_jobs=1).fit(px, py)
    cx, cd = _read(cal)
    cal_probs=[]
    for i in range(len(cd)):
        endpoints=np.arange(FIRST,720,CADENCE,dtype=np.int64)
        cal_probs.append(family.predict_proba(features_many(cx[i],endpoints+1)))
    threshold,calibration=_event_threshold(cal_probs,cd,family.classes_)
    return {"family": family, "pmu": pmu, "threshold": threshold,
            "train_rows": len(y), "pmu_rows": len(py), "train_records": len(_read(train)[1]),
            "cal_records": len(cd),"train_class_counts":{str(c):int((y==c).sum()) for c in range(8)},
            "pmu_class_counts":{str(k):int((py==k).sum()) for k in np.unique(py)},"calibration":calibration}


def _andescnn_features(record, ends, starts=None, previous=None):
    """Causal Li-Wang spectral representation over electrical PMU channels."""
    from spectral import modes, forecast
    import spectral as spectral_module
    _runtime_check(spectral_module)
    results=[]
    def channels(raw):
        raw=np.asarray(raw,np.float64)
        v=np.exp(np.clip(raw[:,:,0],-2,2)); va=np.unwrap(raw[:,:,1],axis=0)
        cur=np.maximum(0.,raw[:,:,2]); ia=np.unwrap(np.deg2rad(raw[:,:,3]),axis=0)
        valid=raw[:,:,4]>.5
        freq=np.zeros_like(va); freq[1:]=np.diff(va,axis=0)*30/(2*np.pi)
        power=v[:,:7]*cur[:,:7]*np.cos(va[:,:7]-ia[:,:7])
        freq=np.clip(freq,-4.,4.); power=np.clip(power/100.,-8.,8.)
        freq[~valid]=np.nan; power[~valid[:,:7]]=np.nan
        return np.column_stack((v,freq,power))
    base=np.asarray(record[:min(30,len(record))],np.float64)
    baseline=channels(base)
    with np.errstate(invalid="ignore"):
        center=np.nanmedian(baseline,axis=0)
    center=np.nan_to_num(center,nan=0.)
    ends=np.asarray(ends,dtype=int)
    starts=ends-30 if starts is None else np.asarray(starts,dtype=int)
    previous=[None]*len(ends) if previous is None else list(previous)
    for ix,end in enumerate(ends):
        a=int(starts[ix]); w=np.asarray(record[a:int(end)], np.float64)
        # The reporter provides voltage log-ratio, angle, frequency and signed
        # current gain. Derive the three Li-Wang signal groups without future
        # samples: 8 voltages, 8 local frequencies, and 7 signed V*I channels.
        valid=w[:,:,4]>.5
        z=channels(w)-center
        z=np.nan_to_num(z,nan=0.,posinf=0.,neginf=0.)
        # Fill the first causal reports to the fixed 30-row CNN-F window.
        if len(z)<30: z=np.pad(z,((30-len(z),0),(0,0)),mode="edge")
        z=z[-30:]
        # Causal DMD continuation subtraction from the preceding 30 reports,
        # with a two report forecast gap as in the Li–Wang adaptation.
        prior=previous[ix]
        if prior is not None and a-int(prior)-2 >= 8:
            old=np.asarray(record[int(prior):a-2],np.float64)
            oldz=np.nan_to_num(channels(old)-center,nan=0.,posinf=0.,neginf=0.)
            for group in (slice(0,8),slice(8,16),slice(16,23)):
                try:
                    continuation=forecast(oldz[:,group],30,2)
                    z[:,group] -= np.clip(continuation,-20.,20.)
                except (FloatingPointError,ValueError,np.linalg.LinAlgError):
                    # Keep the causal un-subtracted spectral input if a DMD
                    # fit is singular or its continuation is nonfinite.
                    pass
        ev=np.zeros((9,3),np.float32); sv=np.zeros((9,2),np.float32)
        for j,g in enumerate((slice(0,8),slice(8,16),slice(16,23))):
            roots,_,sing=modes(z[:,g])
            order=np.argsort(-roots.real,kind="stable"); ev[:len(roots),j]=roots.real[order]
            if j<2: sv[:len(sing),j]=np.log1p(np.clip(sing,0,1e8))
        results.append((ev,sv))
    return np.stack([r[0] for r in results]),np.stack([r[1] for r in results])


def _cnn_fit(train, cal, output):
    import torch
    from torch import nn
    torch.set_num_threads(1); os.environ["OMP_NUM_THREADS"]="1"
    from classifier import CNN
    import classifier as classifier_module
    _runtime_check(classifier_module)
    # Fit the published post-trigger CNN-F task: physical-family classification
    # on the 30 causal reports beginning at the event onset. Calibration/fit
    # labels choose examples only; inference onset comes from the shared tree.
    def samples(folder):
        rec, design=_read(folder); feats=[]; labels=[]
        for i,row in enumerate(design):
            ordered=sorted(row.get("truth",[]),key=lambda e:int(e["onset"]))
            for e in ordered:
                code=int(e["code"])
                if code not in (1,2,3,4): continue
                onset=int(e["onset"]); prev=[int(q["onset"]) for q in ordered if int(q["onset"])<onset]
                previous=max(prev) if prev else None
                aa,bb=_andescnn_features(rec[i],[onset+30],starts=[onset],previous=[previous])
                feats.append((aa[0],bb[0])); labels.append(code-1)
        return [np.stack([q[k] for q in feats]).astype("float32") for k in (0,1)], np.asarray(labels)
    (tx,ty),(vx,vy)=samples(train),samples(cal)
    tx=[torch.tensor(a)[:,None] for a in tx]; vx=[torch.tensor(a)[:,None] for a in vx]
    means=[a.mean(0,keepdim=True) for a in tx]; scales=[a.std(0,keepdim=True).clamp_min(1e-6) for a in tx]
    tx=[(a-m)/s for a,m,s in zip(tx,means,scales)]; vx=[(a-m)/s for a,m,s in zip(vx,means,scales)]
    ty=torch.tensor(ty).long(); vy=torch.tensor(vy).long(); best=None; runs=[]
    for seed in (19,37,101):
        torch.manual_seed(seed); net=CNN(n_classes=4); opt=torch.optim.RMSprop(net.parameters(),lr=.001,alpha=.9,weight_decay=.001)
        lossfn=nn.CrossEntropyLoss(); bestloss=float("inf"); bestepoch=0
        for ep in range(100):
            net.train()
            for ids in torch.randperm(len(ty)).split(30):
                opt.zero_grad(); lossfn(net(tx[0][ids],tx[1][ids]),ty[ids]).backward(); opt.step()
            net.eval()
            with torch.no_grad(): cur=lossfn(net(vx[0],vx[1]),vy).item()
            if cur<bestloss: bestloss=cur; bestepoch=ep; state={k:v.clone() for k,v in net.state_dict().items()}
            if ep-bestepoch>=12: break
        runs.append({"seed":seed,"validation_loss":bestloss,"epoch":bestepoch+1})
        if best is None or bestloss<best[0]: best=(bestloss,seed,state)
    threshold=0.0 # triggered post-onset adaptation always returns a physical family
    calibration={"conditioning":"shared causal ExtraTrees alarm/measurement-integrity front end",
        "selection":"four-class physical family argmax; no event gate threshold",
        "train_events":int(len(ty)),"train_class_counts":{str(k+1):int((ty==k).sum()) for k in range(4)},
        "validation_events":int(len(vy)),"validation_class_counts":{str(k+1):int((vy==k).sum()) for k in range(4)},
        "calibration_events":int(sum(1 for row in _read(cal)[1] for e in row.get("truth",[]) if int(e["code"]) in (1,2,3,4))),
        "calibration_class_counts":{str(k+1):sum(1 for row in _read(cal)[1] for e in row.get("truth",[]) if int(e["code"])==k+1) for k in range(4)}}
    torch.save({"weights":best[2],"means":means,"scales":scales,"threshold":threshold,"seed":best[1],"runs":runs,
                "calibration":calibration,"n_classes":4},output)
    return threshold,calibration


class _Reader:
    def __init__(self, bundle, name):
        self.name=name; self.threshold=float(bundle["threshold"]); self.family=bundle.get("family")
        self.pmu=bundle.get("pmu"); self.cnn=bundle.get("cnn")
        self.electrical = None
        self.torque = None
        self._alarms={}
        self._cursor=FIRST
        self._counts={c:0 for c in range(1,8)}
        self._active={c:False for c in range(1,8)}
        self._quiet={c:0 for c in range(1,8)}
        self._raw=None
        self._front_bundle=bundle.get("frontend")
        self._front=_Reader(self._front_bundle,"trees") if name=="cnnf" and self._front_bundle is not None else None

    def predict(self, prefix):
        x=np.asarray(prefix,dtype=np.float32)
        if x.ndim!=3 or x.shape[1:]!=(8,5) or len(x)<FIRST or not np.isfinite(x).all(): return []
        # Permit both normal growing-prefix replay and independent full-record
        # calls on the same adapter instance. Reset only when the supplied
        # bytes are not an extension of the preceding prefix.
        if self._raw is not None and (len(x)<len(self._raw) or
                not np.array_equal(x[:len(self._raw)],self._raw)):
            self._cursor=FIRST; self._alarms.clear()
            self._counts={c:0 for c in range(1,8)}; self._active={c:False for c in range(1,8)}
            self._quiet={c:0 for c in range(1,8)}
            if self.name=="cnnf": self._front=_Reader(self._front_bundle,"trees")
        self._raw=x.copy()
        if self.name=="cnnf": return self._predict_cnn(x)
        for pub in range(self._cursor,len(x),CADENCE):
            end=pub+1
            row=features_many(x,np.array([end])); p=self.family.predict_proba(row)[0]; labs=self.family.classes_
            i=int(np.argmax(p)); code=int(labs[i]); score=float(p[i])
            pmu=str(self.pmu.classes_[int(np.argmax(self.pmu.predict_proba(row)[0]))]) if code in (5,6,7) else ""
            # Five consecutive causal decisions confirm a declaration.
            # A declaration stays active until its own class score is quiet
            # for 15 decisions, preventing one sustained event from becoming
            # a stream of duplicate alarms.
            baseline=float(p[list(labs).index(0)])
            for c in range(1,8):
                cp=float(p[list(labs).index(c)]) if c in labs else 0.
                self._counts[c]=self._counts[c]+1 if c==code and score>=self.threshold and score>baseline else 0
                if self._active[c]:
                    self._quiet[c]=self._quiet[c]+1 if cp<self.threshold*.5 else 0
                    if self._quiet[c]>=15: self._active[c]=False; self._quiet[c]=0
            if code in self._counts:
                if self._counts[code]<PERSIST or score<=baseline or self._active[code]: continue
            if code==0 or score<self.threshold or score<=baseline: continue
            onset=max(0,pub-30)
            source=""
            if code in (1,2,4): source,onset=_best_native_source(x,pub,code)
            elif code in (3,6): source,onset=_best_torque_source(x,pub)
            elif code in (5,7):
                source=pmu
                if pmu.startswith("PMU"):
                    ch=PMUS.index(int(pmu.removeprefix("PMU")))
                    drops=np.flatnonzero((x[1:,ch,4]<=.5)&(x[:-1,ch,4]>.5))+1
                    recent=drops[(drops>=max(1,pub-45))&(drops<=pub)]
                    if len(recent): onset=int(recent[-1])
            alarm={"code":code,"source":source,"detected":int(pub),"published":int(pub),"onset_est":int(onset)}
            if code in (5,7): alarm["pmu"]=pmu
            if code==6: alarm["pmu"]=pmu
            self._alarms[(code,int(pub))]=alarm
            self._active[code]=True; self._quiet[code]=0; self._counts[code]=0
        self._cursor += max(0, (len(x)-self._cursor+CADENCE-1)//CADENCE)*CADENCE
        return [dict(a) for a in sorted(self._alarms.values(),key=lambda q:(q["published"],q["code"]))]

    def _predict_cnn(self,x):
        import torch
        triggered=self._front.predict(x); current=len(x)-1
        for alarm in triggered:
            code=int(alarm.get("code",0)); key=(code,int(alarm.get("published",0)),str(alarm.get("pmu","")))
            if code in (5,6,7):
                self._alarms[key]=dict(alarm); continue
            if code not in (1,2,3,4) or key in self._alarms: continue
            onset=int(alarm.get("onset_est",alarm.get("detected",current)))
            publish=max(onset+29,int(alarm.get("published",current)))
            if publish>current or onset<0 or onset+30>len(x): continue
            prior=[int(a.get("onset_est",a.get("detected",0))) for a in triggered
                   if int(a.get("code",0)) in (1,2,3,4)
                   and int(a.get("published",0))<=publish
                   and int(a.get("onset_est",a.get("detected",0)))<onset]
            previous=max(prior) if prior else None
            a,b=_andescnn_features(x,[onset+30],starts=[onset],previous=[previous])
            z=[(torch.tensor(q,dtype=torch.float32)[:,None]-m)/s for q,m,s in zip((a,b),self.cnn["means"],self.cnn["scales"])]
            with torch.no_grad(): logits=self.cnn["model"](z[0],z[1])
            family=int(logits.argmax(1).item())+1
            if family==3:
                source,onset_rank=_best_torque_source(x,publish)
            else:
                source,onset_rank=_best_native_source(x,publish,family)
            result={"code":family,"source":source,"detected":int(alarm.get("detected",publish)),
                "published":publish,"onset_est":int(onset_rank if source else onset)}
            self._alarms[key]=result
        return [dict(a) for a in sorted(self._alarms.values(),key=lambda q:(q["published"],q["code"],str(q.get("pmu",""))))]


def _native_source(raw, onset, code):
    """Rank against native ANDES response templates through the live PMU mask."""
    global _NATIVE_OBSERVER
    from bayes_v3 import electrical
    _runtime_check(electrical)
    from bayes_v3.electrical import ElectricalObserver, coordinates, PROJECT, PRE, POST, SCALE
    if _NATIVE_OBSERVER is None: _NATIVE_OBSERVER=ElectricalObserver()
    observer=_NATIVE_OBSERVER
    left=max(0,int(onset)-PRE); right=int(onset)+POST
    if right>len(raw) or left!=int(onset)-PRE: return "",float("-inf")
    w=np.asarray(raw[left:right],np.float64)
    mask=np.repeat(np.all(w[:,:,4]>.5,axis=0)[:,None],4,axis=1); mask[-1,3]=False
    ids=np.flatnonzero((observer.codes==int(code)) & (mask[:,0].sum()>=3))
    if not len(ids): return "",float("-inf")
    y=coordinates(w); obs=(PROJECT@y[:,mask]).ravel()
    sig,_=observer._catalog(mask); sig=sig[ids]
    norm=np.einsum("ij,ij->i",sig,sig); dot=sig@obs
    amp=np.clip(dot/np.maximum(norm,1e-20),.40,2.05)
    gain=2*amp*dot-amp*amp*norm
    j=int(np.argmax(gain)); return str(observer.sites[ids[j]]),float(gain[j])


def _torque_source(raw, onset):
    """Rank torque events against the frozen ANDES impulse-response bank."""
    from bayes_v3 import torque_innovation
    _runtime_check(torque_innovation)
    from bayes_v3.torque_innovation import TorqueInnovation, LEFT, RIGHT
    left=int(onset)-LEFT; right=int(onset)+RIGHT
    if left<0 or right>len(raw): return "",float("-inf")
    result=TorqueInnovation().evaluate(np.asarray(raw[left:right],np.float64))
    return (str(result[0]),float(result[1])) if result else ("",-1.)


def _best_native_source(raw,pub,code):
    best=("",max(0,int(pub)-30),-1.)
    causal=np.asarray(raw[:int(pub)+1])
    for onset in range(max(12,int(pub)-45),int(pub)-2):
        site,score=_native_source(causal,onset,code)
        if score>best[2]: best=(site,onset,score)
    return best[0],best[1]


def _best_torque_source(raw,pub):
    best=("",max(12,int(pub)-30),-1.)
    causal=np.asarray(raw[:int(pub)+1])
    for onset in range(max(12,int(pub)-45),int(pub)-23):
        site,score=_torque_source(causal,onset)
        if score>best[2]: best=(site,onset,score)
    return best[0],best[1]


def build(name, weights_dir=None):
    """Load a trained adapter by name (``trees`` or ``cnnf``)."""
    import joblib
    folder=Path(weights_dir) if weights_dir else OUT
    if name=="trees":
        path=folder/"trees.joblib"
        if not path.is_file(): raise FileNotFoundError(path)
        b=joblib.load(path)
    elif name=="cnnf":
        import torch
        from classifier import CNN
        import classifier as classifier_module
        _runtime_check(classifier_module)
        torch.set_num_threads(1)
        path=folder/"cnnf.pt"
        if not path.is_file(): raise FileNotFoundError(path)
        raw=torch.load(path,map_location="cpu",weights_only=False); net=CNN(n_classes=4).eval(); net.load_state_dict(raw["weights"])
        tree=joblib.load(folder/"trees.joblib")
        raw["model"]=net; b={"threshold":raw["threshold"],"cnn":raw,"pmu":tree["pmu"],"frontend":tree}
    else: raise ValueError("name must be trees or cnnf")
    return _Reader(b,"trees" if name=="trees" else "cnnf")


def train(train=DATA/"train", cal=DATA/"cal", output=OUT):
    """Fit both controls on TRAIN and choose operating points on CAL only."""
    output=Path(output); output.mkdir(parents=True,exist_ok=True)
    train=Path(train); cal=Path(cal)
    bundle=_tree_fit(train,cal)
    import joblib
    tp=output/"trees.joblib"; joblib.dump(bundle,tp,compress=3)
    ct,cnn_calibration=_cnn_fit(train,cal,output/"cnnf.pt")
    # The same independently trained PMU identity head serves both family
    # controls, keeping physical site/PMU localization out of the CNN logits.
    manifest={"status":"DEVELOPMENT_ONLY","source_sha256":_sha(Path(__file__)),"train_pmu_sha256":_sha(train/"pmu.npy"),
        "train_design_sha256":_sha(train/"design.json"),"cal_pmu_sha256":_sha(cal/"pmu.npy"),
        "cal_design_sha256":_sha(cal/"design.json"),"thresholds":{"trees":bundle["threshold"],"cnnf":ct},
        "eventwise_calibration":{"trees":bundle["calibration"],"cnnf":cnn_calibration},
        "catalogue_sha256":{"native_electrical":_sha(RUNTIME_ROOT/"src/bayes_v3/native_bank.npz"),
            "native_torque":_sha(RUNTIME_ROOT/"src/bayes_v3/torque_history.npz")},
        "runtime_sources":{"electrical.py":_sha(RUNTIME_ROOT/"src/bayes_v3/electrical.py"),
            "torque_innovation.py":_sha(RUNTIME_ROOT/"src/bayes_v3/torque_innovation.py"),
            "spectral.py":_sha(RUNTIME_ROOT/"src/experiments/second_family/spectral.py"),
            "classifier.py":_sha(RUNTIME_ROOT/"src/experiments/second_family/classifier.py")},
        "artifacts":{"trees.joblib":_sha(tp),"cnnf.pt":_sha(output/"cnnf.pt")},
        "training":{"tree_rows":bundle["train_rows"],"tree_class_counts":bundle["train_class_counts"],
            "pmu_rows":bundle["pmu_rows"],"pmu_class_counts":bundle["pmu_class_counts"],"cal_records":bundle["cal_records"],
            "cnnf":cnn_calibration},
        "scope":"causal development-trained controls; family detection separate from shared physical localization"}
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    return manifest


if __name__=="__main__":
    ap=argparse.ArgumentParser(); ap.add_argument("--train",default=str(DATA/"train")); ap.add_argument("--cal",default=str(DATA/"cal")); ap.add_argument("--output",default=str(OUT))
    a=ap.parse_args(); print(json.dumps(train(a.train,a.cal,a.output),indent=2))
