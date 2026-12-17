"""Post-grading, label-assisted check. Companion trajectories are never used for predictions."""
import csv
import numpy as np
from cli import trajectory_shift as s
from models import trajectory_rescue as scan

pre = scan.pr


def stats(a,control,e,calls,reader):
    t = e["onset"]
    p = slice(t-12,t)
    _,live,step,pulse = pre.pb.observations(a)
    baseline = pre.pb.observations(control)[3]
    mode,mu,_ = reader.forecast(a)
    mode0,mu0,_ = reader.forecast(control)
    y = pulse[t,pre.N:]
    z = baseline[t,pre.N:]
    signal = y-z
    innovation = (y-mu[t])-(z-mu0[t])
    _,_,schur = reader.condition(int(mode[t]),(True,)*7)
    sig = reader.fixed["signals"][9:10,pre.N:]
    def score(v):
        return float(pre.project(v[None],schur,sig)[0,0])
    window = np.arange(t-8,t+9)
    angle = np.unwrap(a[:,:,3].astype(float),period=360.,axis=0)
    stable = np.array([np.all(np.ptp(angle[i-scan.PRE:i],axis=0)<8*scan.SIGMA) for i in window])
    jump = np.linalg.norm(step[:,3::4],axis=1)
    veto = np.array([np.max(jump[i-scan.PRE:i+scan.LENGTH])>10 for i in window])
    eligible = [int(ti) for rows,mask,v in scan.candidates(a,calls,live) for ti in rows if ti in window]
    diff = (a[t:t+90,:,3].astype(float)-control[t:t+90,:,3]+180)%360-180
    return dict(onset=t,prefix_max=float(abs(a[p]-control[p]).max()),
            active=int(mode[t]),control_active=int(mode0[t]),
            signal_norm=float(np.linalg.norm(signal)),innovation_norm=float(np.linalg.norm(innovation)),
            relative_change=float(np.linalg.norm(innovation-signal)/max(np.linalg.norm(signal),1.e-12)),
            onset_score=score(y-mu[t]),same_schur_without_prediction=score(y),
            stable_candidates=int(stable.sum()),stable_clear=int((stable&~veto).sum()),
            eligible=len(eligible),peak_deg39=float(abs(diff[:,7]).max()))


def main():
    s.guard()
    assert s.base.read(s.RESULT)["predictions"]==s.base.digest(s.PRED)
    calls = s.base.read(s.PRED)["calls"]["challenge"]
    x,z = (s.data(p) for p in s.PANELS)
    main_rows,focus = [s.json.loads(s.member(p,"labels.json"))["rows"] for p in s.PANELS]
    by = {(r["block"],r["family"]):i for i,r in enumerate(main_rows)}
    reader = s.reader()
    out = []
    for i,r in enumerate(focus):
        family = r["family_id"]
        if family=="loss39":
            continue
        b = r["block"]
        j = by[b,"quiet" if family=="alone" else "switch"]
        assert r["noise"]==main_rows[j]["noise"]
        e = r["truth"][-1]
        v = stats(z[i],x[j],e,calls[i]["AF"],reader)
        out.append(dict(row=i,block=b,family=family,control=j,**v))
    with (s.OUT/"mechanism.csv").open("w",encoding="utf8",newline="") as fp:
        writer = csv.DictWriter(fp,out[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(out)
    for family in ("alone","after_line"):
        rows = [r for r in out if r["family"]==family]
        assert len(rows)==36
        print(family)
        for k in ("prefix_max","relative_change","active","stable_candidates","stable_clear","eligible","peak_deg39"):
            v = [r[k] for r in rows]
            print(k,"nonzero",np.count_nonzero(v),"range",min(v),max(v))


if __name__=="__main__":
    with s.previous.ref.threadpool_limits(1):
        main()
