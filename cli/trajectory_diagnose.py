"""Label-assisted mechanism check on the earlier draw only. Never consumed by a reader."""
import csv
import io
import json
import zipfile
import numpy as np
from cli import split_read as old
from models import trajectory_rescue as scan

pre = scan.pr
OUT = old.ROOT/"reproducibility/trajectory_shift"
DEST = OUT/"historical39.csv"


def diagnose(a, quiet, event, engine):
    t,u = event["onset"],event["end"]
    local = slice(t-8,t+9)
    prefix = engine.engine
    _,live,step,w = pre.pb.observations(a)
    assert live.all()
    mode,mu,_ = prefix.forecast(a)
    _,_,schur = prefix.condition(int(mode[t]),(True,)*7)
    cov = prefix.covs[mode[t]]
    s = prefix.fixed["signals"]
    post = w[:,pre.N:]
    v = s[:,pre.N:]
    no_prefix = pre.project(post,cov[pre.N:,pre.N:],v)
    no_mean = pre.project(post,schur,v)
    z = pre.project(post-mu,schur,v)
    back = -pre.project(w,cov,s)
    allowed = pre.quiet_enough(step)
    pair = pre.pb.pair(np.maximum(z,0)*allowed[:,None],np.maximum(back,0)*allowed[:,None],3)
    assert (mode[local]==mode[t]).all()
    # The actual AF admission score also maximizes over all sites and allowed durations.
    pack = pre.pb.scores(a,prefix.fixed)
    raw,_ = prefix.proposals(a,pack)
    assert not [k for k,val in raw[3] if abs(k-t)<=8 and val>=pre.CUT]
    # At the instant of removal a step response is still present. Retain that tail.
    obs = engine.step(a)[:,:7,9]/pre.ANGLE_UNIT
    onset = obs[pre.pb.TAU.clip(min=0)]-obs[(pre.pb.TAU-1).clip(min=0)]
    r = pre.pb.TAU+u-t
    off = (obs[r]-obs[r-1]-onset).reshape(1,-1)
    physical = pre.project(w[u:u+1],cov,off)[0,0]
    # Counterfactual pulse signal measured by subtraction at the same plant and noise seed.
    d = a[t:t+scan.LENGTH,:,3].astype(float)-quiet[t:t+scan.LENGTH,:,3]
    d = (d+180.)%360.-180.
    best = [scan.search(a,[],engine.step(a),flag)[0] for flag in (True,False)]
    return dict(t=t,duration=u-t,torque=event["strength"],regime=int(mode[t]),
        pre_diff=float(np.max(np.abs(a[t-12:t,:,:4]-quiet[t-12:t,:,:4]))),
        onset_gate=int(allowed[t]),end_gate=int(allowed[u]),
        phase39_peak_deg=float(abs(d[:,7]).max()),phase39_sd_deg=float(quiet[:,7,3].std()),
        unconditioned=no_prefix[t,9],zero_mean_same_schur=no_mean[t,9],forecast=z[t,9],
        negative_onset=back[u,9],finite_end=physical,peak_pair=float(pair[local].max()),
        best_site=best[0][2],timing_error=best[0][1]-t,relative_error=best[0][0],
        seven_site=best[1][2],seven_timing_error=best[1][1]-t,seven_error=best[1][0])


def historical():
    zfile = old.OUT/"joint.zip"
    assert old.digest(zfile)==old.document("seal.json")["arms"]["joint"]["archive"]
    with zipfile.ZipFile(zfile) as z:
        x = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
        labels = json.loads(z.read("labels.json"))["rows"]
    by = {(r["block"],r["family"]):a for a,r in zip(x,labels,strict=True)}
    engine = scan.Reader(old.reader(),np.load(OUT.parent/"trajectory_map/phase39.npy",allow_pickle=False))
    out = []
    for i,r in enumerate(labels):
        if r["family"]!="other" or r["truth"][0]["bus"]!=39:
            continue
        assert old.document("calls.json")["calls"][i]["AF"]==[]
        b = r["block"]
        mass = r["plant"]["effective"]["GENROU.M"]
        out.append(dict(record=i,block=b,M39=mass[-1],M_ratio=mass[-1]/np.median(mass[:-1]),
                        **diagnose(x[i],by[b,"quiet"],r["truth"][0],engine)))
    assert len(out)==6
    return out


if __name__=="__main__":
    with old.threadpool_limits(1):
        rows = historical()
    with DEST.open("w",encoding="utf8",newline="") as stream:
        writer = csv.DictWriter(stream,rows[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for k in rows[0]:
        print(k,np.round([r[k] for r in rows],4))
