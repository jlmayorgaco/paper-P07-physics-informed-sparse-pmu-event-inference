import argparse
import hashlib
import io
import json
import sys
from pathlib import Path
import zipfile
from collections import defaultdict

import numpy as np

parser=argparse.ArgumentParser(description="Diagnostico retrospectivo de contraste, sin reentrenar el IEKF")
parser.add_argument("repository",type=Path, nargs="?",default=Path.cwd())
args=parser.parse_args()
repo=args.repository.resolve()
sys.path.insert(0,str(repo))
from models.fault_site_certificate import locate_drop,phase_features

folder=repo/"reproducibility"/"fault_site_certificate"
def data(name):
    return json.loads((folder/(name+".json")).read_text())
def raw_scores(sc):
    return np.asarray([sc["active"],sc["after"],sc["full"]])
def old_scores(sc):
    return np.asarray([sc["pair_active"],sc["pair_full"]-sc["pair_active"],sc["pair_full"]])
def describe(v):
    return np.around(np.quantile(v,[0,.5,1],axis=0),5).tolist()
names=("active","recovery","full")
source_sites=(23,35)
splits=data("freeze")["records"]
bank=data("development_scores")
scores_by_site={b:np.asarray([old_scores(bank[r["id"]]) for r in splits if r["split"]=="calibration" and r["bus"]==b]) for b in source_sites}
meds=np.asarray([np.median(scores_by_site[b],axis=0) for b in source_sites]); thresholds=meds.mean(axis=0)
print("calibration n, medians, threshold:",[len(scores_by_site[b]) for b in source_sites],meds.tolist(),thresholds.tolist())
old=data("test_scores"); ctx=data("context_scores"); pair=data("pair_scores")
groups=[("original",[(r["id"],r["pair"],r["bus"],c,
                       raw_scores(ctx[r["id"]]["uncertain"]) if c else old_scores(old[r["id"]]),
                       "context_pmu" if c else "test_pmu")
                      for r in splits if r["split"]=="test" for c in (False,True)]),
        ("companion",[(r["id"],r["pair"],r["bus"],r["context"],raw_scores(pair[r["id"]]),"pair_pmu") for r in data("pair_freeze")["records"]])]
def record(z,rid):
    with zipfile.ZipFile(folder/(z+".zip")) as archive:
        return np.load(io.BytesIO(archive.read(rid+".npy")),allow_pickle=False)

for label,rows in groups:
    assert len(set((p,b,c) for _,p,b,c,_,_ in rows))==len(rows)==32
    G={};features={};onsets={}
    for rid,p,b,c,scores,archive in rows:
        report=record(archive,rid);onset=locate_drop(report)
        features[p,b,c]=phase_features(report,onset)
        G[p,b,c]=scores;onsets[p,b,c]=onset
    print("\nCOHORT", label)
    for c in (False,True):
        pred=np.array([sc for _,_,_,cc,sc,_ in rows if c==cc])
        truth=np.array([b==35 for _,_,b,cc,_,_ in rows if c==cc])[:,None]
        print("context",c,"original, centered, N",np.sum((pred>0)==truth,axis=0).tolist(),np.sum((pred>thresholds)==truth,axis=0).tolist(),len(pred))
        print("score extrema by source",[(b,describe(pred[truth[:,0]==(b==35)])) for b in source_sites])
        P=sorted(set(p for _,p,_,_,_,_ in rows)); sep=np.stack([G[p,35,c]-G[p,23,c] for p in P])
        print("paired contrast ranges",describe(sep),"parents correctly ordered",np.sum(sep>0,axis=0).tolist())
    for phase in (0,1):
        cos=[];ratio=[];interaction=[];translation=[];bm=[];moved=[]
        for p in P:
            F=lambda b,c:features[p,b,c][phase]
            d0=F(35,False)-F(23,False);d1=F(35,True)-F(23,True)
            c0=(F(35,False)+F(23,False))/2;c1=(F(35,True)+F(23,True))/2
            n0=np.linalg.norm(d0);n1=np.linalg.norm(d1)
            cos.append(np.dot(d0,d1)/(n0*n1)); ratio.append(n1/n0)
            interaction.append(np.linalg.norm(d1-d0)/n0)
            translation.append(np.linalg.norm(c1-c0)/n0)
            bm.append(np.dot((c1-c0),d0)/n0**2)
            moved.extend([onsets[p,b,True]-onsets[p,b,False] for b in source_sites])
        print(names[phase],"raw pairs: cos, norm ratio, relative interaction, relative centre translation, along-axis centre shift, shifts",describe(cos),describe(ratio),describe(interaction),describe(translation),describe(bm),set(moved))
    for q in range(3):
        shifts=[(G[p,35,True][q]-G[p,35,False][q],G[p,23,True][q]-G[p,23,False][q]) for p in P]
        print(names[q],"change in physical score with load for (35,23), min/median/max:",describe(shifts))
for fn in ['development_scores.json','freeze.json','test_scores.json','test_pmu.zip','context_scores.json','context_pmu.zip','pair_freeze.json','pair_scores.json','pair_pmu.zip']:
    print(hashlib.sha256((folder/fn).read_bytes()).hexdigest(),fn)

