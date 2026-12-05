"""Calibrate return-versus-new evidence on past panels and freeze for a new replay."""
import os
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key] = '1'

import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli.rival_study import sha, save
from cli.switch_pair_fit import PANELS, load_panel
from models import switch_pair
from models.recovery_return import FIT, RecoveryReader
from models.rival_reader import FIRST, CADENCE
from reproducibility import bootstrap
from scripts.recount_asset_decisions import recount

EVIDENCE = ROOT/'reproducibility/recovery_return'
PREVIOUS = ROOT/'reproducibility/switch_pair/freeze.json'


def verify_previous():
    if sha(PREVIOUS)!='7bbe854c356fcc96f3ebe083c7f6054545f15669ad5547599da358dc165a2d0b':
        raise ValueError('Previous study freeze changed')
    files = json.loads(PREVIOUS.read_bytes())['files']
    for name, expected in files.items():
        if sha(ROOT/name)!=expected:
            raise ValueError(f'Previous experiment asset changed: {name}')
    return files


def metrics(rows):
    counted,_ = recount(rows)
    return dict(**counted['counts'],macro_f1=counted['macro_f1'])


def timed(alarms):
    return {'alarms':[dict(a,publish_call_end_seconds=a['published']/30.) for a in alarms]}


def fit():
    verify_previous()
    bootstrap.activate()
    previous = switch_pair.build()
    policies = [(a,g) for a in (1.,2.,4.) for g in (2.,4.,8.)]+[(None,None)]
    frontier = {p:{} for p in policies}
    baseline = {}
    for name,path in {**PANELS,'last': ROOT/'output/switch_pair/held'}.items():
        raws,design = load_panel(path)
        outcomes = {p:[] for p in policies}
        prior = []
        for raw,row in zip(raws,design,strict=True):
            old = previous.fitted.new_stream(mode='hybrid').predict(raw)
            pairs = previous.bank.proposals(raw,np.arange(FIRST,len(raw),CADENCE))
            prior.append((row,timed(switch_pair.merge_calls(old,pairs,previous.cut,[]))))
            for p in policies:
                model = RecoveryReader(previous,dict(return_advantage=p[0],added_event_gain=p[1]))
                model.process(raw,old,pairs)
                outcomes[p].append((row,timed(model.accepted)))
        baseline[name] = metrics(prior)
        for p in policies:
            frontier[p][name] = metrics(outcomes[p])
        print('Calibration panel complete:',name,flush=True)
    def rank(p):
        rows = frontier[p]
        deficits = [sum(max(baseline[k][m]-v[m],0) for k,v in rows.items())
                    for m in ('detected','joint')]
        excess = sum(max(v['extras']-2,0) for v in rows.values())
        extras = sum(v['extras'] for v in rows.values())
        a,g = p if p[0] is not None else (float('inf'),0.)
        return (*deficits,excess,extras,-a,g)
    selected = min(policies,key=rank)
    policy = dict(return_advantage=selected[0],added_event_gain=selected[1])
    FIT.mkdir(parents=True,exist_ok=True)
    save(FIT/'policy.json',policy)
    save(EVIDENCE/'calibration.json',dict(policy=policy,prior=baseline,selected=frontier[selected],
         frontier=[dict(return_advantage=a,added_event_gain=g,panels=v) for (a,g),v in frontier.items()]))
    print(json.dumps(dict(policy=policy,prior=baseline,selected=frontier[selected])))


def freeze():
    inherited = verify_previous()
    files = set(inherited) | {
        'reproducibility/switch_pair/freeze.json','output/switch_pair/fit/freeze.json',
        'cli/recovery_return_fit.py','cli/recovery_return_replay.py','models/recovery_return.py',
        'scripts/verify_recovery_return.py','scripts/verify_switch_pair.py','simulators/recovery_return_panel.py',
        'output/sequential_graph_risk/fault_clearance/bank/site.npy',
        'output/recovery_return/held/pmu.npy','output/recovery_return/held/design.json',
        'output/recovery_return/fit/policy.json','reproducibility/recovery_return/panel_receipt.json',
        'reproducibility/recovery_return/estimation_protocol.json','reproducibility/recovery_return/panel_protocol.json',
        'reproducibility/recovery_return/calibration.json'}
    receipt = json.loads((EVIDENCE/'panel_receipt.json').read_bytes())
    digests = {k:sha(ROOT/k) for k in sorted(files)}
    for k in ('protocol_sha256','case_sha256','generator_sha256','pmu_sha256','design_sha256'):
        if receipt[k] not in digests.values():
            raise ValueError(f'Cannot bind panel receipt: {k}')
    result = dict(schema=1,files=digests,panel_receipt='reproducibility/recovery_return/panel_receipt.json',
        predecessor_sha256=sha(PREVIOUS),status='sealed before prediction on new development records')
    save(FIT/'freeze.json',result)
    save(EVIDENCE/'freeze.json',result)
    print('Freeze:',sha(FIT/'freeze.json'),len(files),'files')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['fit','freeze'])
    (fit if parser.parse_args().stage=='fit' else freeze)()
