"""Assisted development diagnostic of a supplied electrical mode; not accuracy."""
import os
for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
import argparse
import json
from pathlib import Path
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from reproducibility import bootstrap
bootstrap.activate(bootstrap.DEFAULT_RUNTIME)
from models.autonomous_native_reader import AutonomousNativeReader


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--row',type=int,required=True)
    p.add_argument('--onset',type=int,required=True)
    p.add_argument('--code',type=int,choices=(1,2),required=True)
    p.add_argument('--site',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists(): raise FileExistsError(a.output)
    raw=np.load(ROOT/'output/review_campaign_20261203_changepoint/development_balanced/cal/pmu.npy',mmap_mode='r')[a.row]
    model=AutonomousNativeReader()
    for frame in raw[:a.onset-3]: model.step(np.array(frame,copy=True))
    cp=model._core_snapshot(); start=model.tracker.index
    result={'assisted_mode_diagnostic':True,'not_event_accuracy':True,'row':a.row,
            'supplied_code':a.code,'supplied_site':a.site,'supplied_onset':a.onset,'branches':[]}
    for action_at in (None,a.onset-1,a.onset,a.onset+1):
        model._restore(cp); records=[]
        before=model.tracker.filter.log_evidence
        for k in range(start+1,a.onset+6):
            row=model.tracker.step(np.array(raw[k],copy=True))
            model.decoder.update(row,decide=False)
            record={'report':k,'ll':row['log_evidence'],'nis':row['nis'],
                    'e':row['innovation'].tolist(),'Sdiag':np.diag(row['innovation_covariance']).tolist(),
                    'physical_mean':model.tracker.plant.measurement().tolist()}
            if k==action_at:
                model.tracker.apply_mode_now(a.code,a.site,active=True)
                record['physical_after_mode']=model.tracker.plant.measurement().tolist()
            records.append(record)
        result['branches'].append({'action_at':action_at,'log_evidence':model.tracker.filter.log_evidence-before,
                                   'rows':records})
    model.close(); a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x') as f: json.dump(result,f,indent=2,allow_nan=False)
    print([(b['action_at'],b['log_evidence'],[(r['report'],round(r['nis'],2)) for r in b['rows']]) for b in result['branches']])


if __name__=='__main__': main()
