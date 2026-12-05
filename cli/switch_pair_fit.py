"""Calibrate the added two-transition route, then seal it for a separate replay."""
import os
for variable in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[variable] = '1'

import argparse
import json
from pathlib import Path
import shutil
import sys

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from cli.rival_study import sha, save
from cli.asset_replay import PRIOR_WEIGHTS
from models.rival_reader import FIRST, CADENCE
from models.switch_pair import load_bank, fit_covariance, merge_calls
from reproducibility import bootstrap
from scripts.recount_asset_decisions import recount

FIT = ROOT/'output/switch_pair/fit'
EVIDENCE = ROOT/'reproducibility/switch_pair'
TRAIN = ROOT/'output/rival_study/estimation/train'
PANELS = {'internal':ROOT/'output/rival_study/estimation/calibration',
          'preceding':ROOT/'output/asset_decision/combined/seven/cal'}
CUTS = [2.**k for k in range(3,13)] + [float('inf')]


def load_panel(path):
    return np.load(path/'pmu.npy',mmap_mode='r'), json.loads((path/'design.json').read_text(encoding='utf8'))


def fit():
    bootstrap.activate()
    model = joblib.load(ROOT/PRIOR_WEIGHTS)
    train,labels = load_panel(TRAIN)
    covariance,windows,parents = fit_covariance(train,labels)
    bank = load_bank(FIT/'bank.npz',covariance)
    frontier = {cut:{} for cut in CUTS}
    input_hashes = {}
    for name,path in {'train':TRAIN,**PANELS}.items():
        for f in ('pmu.npy','design.json'):
            input_hashes[(path/f).relative_to(ROOT).as_posix()] = sha(path/f)
    old_split = json.loads((ROOT/'output/rival_study/estimation/split.json').read_text(encoding='utf8'))
    for folder,key in ((TRAIN,'fit_inputs'),(PANELS['internal'],'calibration_inputs')):
        if any(sha(folder/name)!=h for name,h in old_split[key].items()):
            raise ValueError('Historical estimation inputs changed')
    previous = json.loads((ROOT/'output/rival_study/fit_freeze.json').read_text(encoding='utf8'))
    if sha(ROOT/PRIOR_WEIGHTS) != previous['weights']['weights/rival/rival.joblib']:
        raise ValueError('The inherited family reader differs from its published freeze')
    receipt = json.loads((ROOT/'reproducibility/asset_decision/combined_receipt.json').read_text(encoding='utf8'))
    if any(sha(PANELS['preceding']/name)!=receipt[key] for name,key in
           [('pmu.npy','combined_array_sha256'),('design.json','combined_design_sha256')]):
        raise ValueError('Previous development panel differs from its publication')
    for name,path in PANELS.items():
        raws,labels = load_panel(path)
        cached = []
        for raw in raws:
            pubs = np.arange(FIRST,len(raw),CADENCE)
            old = model.new_stream('hybrid').predict(raw)
            cached.append((old,bank.proposals(raw,pubs)))
        for cut in CUTS:
            timed = []
            for row,(old,new) in zip(labels,cached,strict=True):
                alarms = merge_calls(old,new,cut,[])
                alarms = [dict(a,publish_call_end_seconds=a['published']/30.) for a in alarms]
                timed.append((row,{'alarms':alarms}))
            metrics,_ = recount(timed)
            frontier[cut][name] = dict(**metrics['counts'], macro_f1=metrics['macro_f1'])
    baseline = frontier[CUTS[-1]]
    def rank(cut):
        m = frontier[cut]
        exact = [(m[k]['joint']-baseline[k]['joint'])/m[k]['events'] for k in PANELS]
        detected = sum((m[k]['detected']-baseline[k]['detected'])/m[k]['events'] for k in PANELS)
        return (-sum(max(m[k]['extras']-2,0) for k in PANELS),min(exact),sum(exact),
                detected,-sum(m[k]['extras'] for k in PANELS),cut)
    best = max(CUTS,key=rank)
    cut = max(CUTS[:-1],key=rank) if np.isinf(best) else best
    policy = dict(cut=cut,covariance=covariance.tolist(),training_windows=windows,
                  training_parents=parents,prior_only_selected=bool(np.isinf(best)))
    record = dict(selection_target_extras_per_panel=2, selected_cut=cut,
                  directly_simulated_sites=bank.simulated_sites, fixed_state_approximation_sites=bank.approximate_sites,
                  prior_only_selected=policy['prior_only_selected'],selected=frontier[cut],
                  prior=baseline,inputs=input_hashes,frontier=[
                      dict(cut=c if np.isfinite(c) else None,panels=frontier[c]) for c in CUTS])
    save(FIT/'policy.json',policy)
    save(EVIDENCE/'calibration.json',record)
    print(json.dumps({k:record[k] for k in ('selected_cut','prior_only_selected','selected','prior')}))


def freeze():
    import andes
    from cli.asset_replay import MODEL_SOURCES, RUNTIME_USED, RUNTIME_REL
    held = json.loads((EVIDENCE/'panel_receipt.json').read_text(encoding='utf8'))
    templates = json.loads((EVIDENCE/'template_receipt.json').read_text(encoding='utf8'))
    case = Path(andes.get_case('ieee39/ieee39_full.xlsx'))
    if sha(case) != held['case_sha256'] or sha(FIT/'bank.npz') != templates['bank_sha256']:
        raise ValueError('Electrical model or paired training bank differs from generation receipt')
    if sha(ROOT/'output/switch_pair/held/generator_as_run.py') != held['generation_source_sha256']:
        raise ValueError('Original trajectory generator differs from generation receipt')
    shutil.copyfile(case, FIT/'ieee39_full.xlsx')
    files = {k for k in MODEL_SOURCES if 'asset_' not in k and 'review_controls' not in k}
    files.update(f'{RUNTIME_REL}/{k}' for k in RUNTIME_USED)
    files.update([PRIOR_WEIGHTS,'output/switch_pair/fit/bank.npz','output/switch_pair/fit/policy.json',
        'models/switch_pair.py','models/rival_reader.py','models/rival_evidence.py','cli/switch_pair_fit.py',
        'cli/switch_pair_replay.py','cli/asset_replay.py','cli/rival_study.py','reproducibility/fifo_replay.py',
        'scripts/recount_asset_decisions.py','simulators/switch_pair_templates.py','simulators/switch_pair_panel.py',
        'reproducibility/switch_pair/estimation_protocol.json','reproducibility/switch_pair/panel_protocol.json',
        'reproducibility/switch_pair/template_receipt.json','reproducibility/switch_pair/calibration.json',
        'reproducibility/switch_pair/panel_receipt.json','output/switch_pair/held/pmu.npy',
        'output/switch_pair/held/design.json','output/switch_pair/held/generator_as_run.py',
        'output/switch_pair/fit/ieee39_full.xlsx','output/sequential_graph_risk/fault_clearance/freeze.json',
        'simulators/rival_development.py',
        f'{RUNTIME_REL}/src/bayes_v2/plants.py',f'{RUNTIME_REL}/runtime_manifest.json'])
    files.update(str(p.relative_to(ROOT).as_posix()) for p in EVIDENCE.glob('*protocol.json'))
    cal=json.loads((EVIDENCE/'calibration.json').read_text(encoding='utf8'))
    files.update(cal['inputs'])
    digests={k:sha(ROOT/k) for k in sorted(files)}
    receipt=dict(schema=1,files=digests,mode='frozen before held predictions',
                 baseline='previous calibrated physical profiles',candidate='previous reader plus switch pair')
    save(FIT/'freeze.json',receipt)
    save(EVIDENCE/'freeze.json',receipt)
    print('Frozen',len(files),'sources and inputs',sha(FIT/'freeze.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['fit','freeze'])
    (fit if parser.parse_args().stage=='fit' else freeze)()
