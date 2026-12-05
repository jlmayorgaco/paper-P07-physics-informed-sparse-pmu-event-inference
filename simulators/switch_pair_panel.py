from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import hashlib, importlib.metadata, json, os, sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulators'))
import rival_development as base
OUT=ROOT/'output/switch_pair/held'
E=ROOT/'reproducibility/switch_pair'
PROTOCOL=E/'panel_protocol.json'
RECEIPT=E/'panel_receipt.json'
FROZEN_BANK=ROOT/'output/sequential_graph_risk/fault_clearance'
BANK_SITES=(8,12,20,26,29,39)
PMUS=base.PMUS
ARMS=('quiet','short_primary_only','long_clear_control','second_fault','second_line','second_torque','second_load','bank_site_fault')

def sha(path:Path)->str: return hashlib.sha256(path.read_bytes()).hexdigest()
def task_run(task):
    os.environ['OPENBLAS_NUM_THREADS']=os.environ['OMP_NUM_THREADS']='1'
    plants=base.setup_runtime()
    block, family, arm, truth, condition, seed, noise_seed=task
    record,audit=plants.simulate_andes_record(truth,condition,seed=seed,noise_seed=noise_seed)
    return {'block':block,'family':family,'arm':arm,'truth':truth,'physical_truth':truth,'condition':condition,'seed':seed,'noise_seed':noise_seed,'audit':audit,'record':record}

def main():
    plants=base.setup_runtime()
    import andes
    from bayes_v2.plants import _integrity_record
    case=Path(andes.get_case('ieee39/ieee39_full.xlsx'))
    catalog=plants.andes_catalog(case)
    lines=catalog['lines']; loads=catalog['loads']
    def line_from_ends(pair):
        return next(x for x in lines if {int(x['a']),int(x['b'])}==set(pair))
    line_1_39=line_from_ends((1,39)); line_16_17=line_from_ends((16,17))
    # A second opening asset must differ from each block's primary branch.
    branch_pairs=[(1,39),(16,17),(2,3),(17,18)]
    primary_lines=[line_from_ends(pair) for pair in branch_pairs]
    secondary_lines=[]
    for i,p in enumerate(primary_lines):
        secondary_lines.append(next(x for x in lines if str(x['idx'])!=str(p['idx']) and int(x['a']) not in (p['a'],p['b']) and int(x['b']) not in (p['a'],p['b'])))
    selected_loads=[loads[i] for i in (0,2,4,6)]
    frozen=json.loads((FROZEN_BANK/'freeze.json').read_text(encoding='utf8'))
    frozen_sites=tuple(int(x) for x in frozen['sites'])
    if frozen_sites!=BANK_SITES: raise AssertionError('frozen bank site list changed')
    blocks=[]
    # Four disjoint operating blocks; each has one short event history, a long clear control,
    # post-clear physical rivals, and an independent frozen-bank site probe.
    primary_specs=[
      {'kind':'fault','bus':32,'source':'BUS32','onset':132,'short_duration':8,'long_duration':60,'gap':60,'scale':.94,'torque_bus':35,'torque_strength':.089,'second_fault_bus':8,'bank_probe_bus':29},
      {'kind':'line','line':primary_lines[0],'onset':177,'short_duration':10,'long_duration':60,'gap':72,'scale':.96,'torque_bus':35,'torque_strength':.110,'second_fault_bus':12,'bank_probe_bus':39},
      {'kind':'fault','bus':20,'source':'BUS20','onset':223,'short_duration':12,'long_duration':60,'gap':84,'scale':.98,'torque_bus':36,'torque_strength':.089,'second_fault_bus':26,'bank_probe_bus':8},
      {'kind':'line','line':primary_lines[1],'onset':268,'short_duration':14,'long_duration':60,'gap':96,'scale':1.00,'torque_bus':36,'torque_strength':.110,'second_fault_bus':29,'bank_probe_bus':39}
    ]
    # Frozen electrical bank probes cover every listed site across four blocks.
    bank_probe=[29,39,8,39]
    torque_map=[(35,.089),(35,.110),(36,.089),(36,.110)]
    design_plan=[]; tasks=[]
    for block,spec in enumerate(primary_specs):
        family=f'switch-b{block:02d}'
        scale=float(spec['scale']); onset=int(spec['onset']); duration=int(spec['short_duration'])
        condition={'load_scale':scale}
        if spec['kind']=='fault':
            primary={'code':1,'source':spec['source'],'bus':int(spec['bus']),'onset':onset,'end':onset+duration,'duration':duration,'strength':1.0}
            long_primary={**primary,'end':onset+int(spec['long_duration']),'duration':int(spec['long_duration'])}
        else:
            line=spec['line']; primary={'code':2,'source':str(line['source']),'line':str(line['idx']),'a':int(line['a']),'b':int(line['b']),'onset':onset,'end':onset+duration,'duration':duration,'strength':1.0}
            long_primary={**primary,'end':onset+int(spec['long_duration']),'duration':int(spec['long_duration'])}
        secondary_onset=onset+duration+int(spec['gap'])
        secfault={'code':1,'source':f"BUS{spec['second_fault_bus']}",'bus':int(spec['second_fault_bus']),'onset':secondary_onset,'end':secondary_onset+9,'duration':9,'strength':1.0}
        sec_line=secondary_lines[block]
        secline={'code':2,'source':str(sec_line['source']),'line':str(sec_line['idx']),'a':int(sec_line['a']),'b':int(sec_line['b']),'onset':secondary_onset,'end':secondary_onset+10,'duration':10,'strength':1.0}
        torque_bus,torque_amp=torque_map[block]
        torque={'code':3,'source':f'BUS{torque_bus}','bus':torque_bus,'onset':secondary_onset,'end':secondary_onset+18,'duration':18,'strength':torque_amp}
        load=selected_loads[block]
        load_evt={'code':4,'source':f"BUS{int(load['bus'])}",'idx':str(load['idx']),'bus':int(load['bus']),'onset':secondary_onset,'end':secondary_onset+18,'duration':18,'strength':.06}
        probe_bus=bank_probe[block]
        probe_onset=max(80,onset-25)
        probe={'code':1,'source':f'BUS{probe_bus}','bus':probe_bus,'onset':probe_onset,'end':probe_onset+duration,'duration':duration,'strength':1.0}
        truths={'quiet':[], 'short_primary_only':[primary], 'long_clear_control':[long_primary],
            'second_fault':[primary,secfault], 'second_line':[primary,secline],
            'second_torque':[primary,torque], 'second_load':[primary,load_evt],
            'bank_site_fault':[probe]}
        seed_base=962_000+block*10_000; noise_seed=seed_base+950
        for arm_i,arm in enumerate(ARMS):
            seed=seed_base+arm_i*17
            truth=truths[arm]
            tasks.append((block,family,arm,truth,condition,seed,noise_seed))
            design_plan.append({'block':block,'global_block_index':block,'family':family,'parent':f'{family}:{arm}','arm':arm,'truth':truth,'condition':condition,'seed':seed,'noise_seed':noise_seed,'scheduled':True})
        spec.update({'family':family,'primary_event':primary,'long_control_event':long_primary,'secondary_onset':secondary_onset,
            'second_fault':secfault,'second_line':secline,'torque':torque,'load':load_evt,'bank_probe':probe,
            'primary_line_asset':None if spec['kind']=='fault' else {'idx':primary['line'],'source':primary['source'],'endpoints':[primary['a'],primary['b']]},
            'secondary_line_asset':{'idx':secline['line'],'source':secline['source'],'endpoints':[secline['a'],secline['b']]}})
        blocks.append(spec)
    E.mkdir(parents=True,exist_ok=True); OUT.mkdir(parents=True,exist_ok=True)
    if any(OUT.iterdir()): raise FileExistsError(f'preserving existing held panel at {OUT}')
    protocol={'study':'Predeclared held development cohort for physical clearing/reclosing switch pairs','purpose':'Native physical generation only; no model, weight, fit, or prediction access.',
      'plant':'Native ANDES IEEE-39 full workbook through bayes_v2.plants.simulate_andes_record','case_sha256':sha(case),'andes_version':importlib.metadata.version('andes'),
      'frozen_electrical_bank':{'path':'output/sequential_graph_risk/fault_clearance','sites':list(BANK_SITES),'freeze_sha256':sha(FROZEN_BANK/'freeze.json'),'inputs_sha256':sha(FROZEN_BANK/'bank/inputs.json'),'site_array_sha256':sha(FROZEN_BANK/'bank/site.npy')},
      'pmus':list(PMUS),'rate_hz':30,'reports':720,'record_shape':[720,8,5],'channels':['log_voltage_magnitude','voltage_angle_rad','current_magnitude_A','current_angle_deg','availability'],
      'blocks':blocks,'arms':list(ARMS),'scheduled_native_integrations':len(tasks),'seed_rule':'962000 + block*10000 + arm_index*17; block noise seed 962000 + block*10000 + 950.',
      'operating_scales':[.94,.96,.98,1.00],'event_duration_reports':{'short_primary':[8,10,12,14],'long_clear_control':60,'second_fault':9,'second_line':10,'torque':18,'load':18},
      'timing_rule':'Short primary onset varies by block (reports 132,177,223,268). Paired second physical interventions begin 60,72,84,96 reports after scheduled short-primary clearance. Long-clear controls preserve the same event with 60-report duration, then clear inside the 24-second native run.',
      'line_assets':{'required_LINE1-39':{'idx':str(line_1_39['idx']),'source':str(line_1_39['source']),'endpoints':[int(line_1_39['a']),int(line_1_39['b'])]},'other_primary':[{'idx':str(x['idx']),'source':str(x['source']),'endpoints':[int(x['a']),int(x['b'])]} for x in primary_lines[1:]],'secondary':[{'idx':str(x['idx']),'source':str(x['source']),'endpoints':[int(x['a']),int(x['b'])]} for x in secondary_lines]},
      'seven_class_coverage':{'1':'short cleared faults at BUS32 and frozen-bank buses; second cleared fault','2':'short line opening with native branch reclose','3':'torque pulses across BUS35/36 and amplitudes .089/.110','4':'reversible 6% PQ load increments','5':'derived PMU dropout overlay','6':'derived mixed torque-plus-dropout view','7':'derived PMU bias overlay'},
      'views':{'native_integrations':32,'derived_views':12,'derived_view_parentage':'record_index links to native parent_record_index; overlay metadata and physical_truth preserved','overlay_plan':'For every block: class 5 dropout and class 7 bias on short_primary_only; class 6 torque-dropout on second_torque. Channels rotate by block through PMUs 2,6,19,29.'},
      'control_scope':'quiet, matched short-primary-only continuation control, and longer 60-report initial disturbance that clears and reconnects within the native record. Native simulator asserts clearing and reconnection; no beyond-horizon un-cleared events are attempted because the authenticated native generator rejects uncleared events.',
      'parallelism':{'workers':2,'BLAS_threads':1},'no_score_access':True}
    protocol['generator_sha256']=sha(Path(__file__))
    PROTOCOL.write_text(json.dumps(protocol,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print('protocol fixed; scheduled',len(tasks),'native integrations',flush=True)
    results=[]; failed=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(task_run,t):t for t in tasks}
        for f in as_completed(futures):
            t=futures[f]
            try:
                r=f.result()
                if r['audit'].get('tds_end_s')!=24.0 or r['audit'].get('pflow') is not True or r['audit'].get('faults_cleared') is not True or r['audit'].get('branches_reconnected') is not True or r['audit'].get('load_restored') is not True:
                    raise ValueError('physical clear/reclose/load restoration audit failed')
                results.append(r); print(f"completed {len(results)}/{len(tasks)} block={r['block']} arm={r['arm']}",flush=True)
            except Exception as e:
                failed.append({'block':t[0],'family':t[1],'arm':t[2],'truth':t[3],'seed':t[5],'noise_seed':t[6],'error':repr(e)})
                print('FAILED',t[0],t[2],repr(e),flush=True)
    order={a:i for i,a in enumerate(ARMS)}
    results.sort(key=lambda r:(r['block'],order[r['arm']]))
    records=[r['record'] for r in results]
    rows=[]
    for i,r in enumerate(results):
        rows.append({'split':'held','block':int(r['block']),'global_block_index':int(r['block']),'family':r['family'],'parent':r['family'],'physical_parent_id':f"switch_pair:{r['family']}:{r['arm']}",'arm':r['arm'],'view_kind':'native','record_index':i,'parent_record_index':i,'truth':r['truth'],'physical_truth':r['truth'],'condition':r['condition'],'seed':r['seed'],'noise_seed':r['noise_seed'],'audit':r['audit']})
    native_by_block_arm={(r['block'],r['arm']):(r['record'],i,r) for i,r in enumerate(results)}
    mixed_channels=(0,2,4,6)
    for block in range(4):
        for code,arm in ((5,'short_primary_only'),(7,'short_primary_only'),(6,'second_torque')):
            found=native_by_block_arm.get((block,arm))
            if found is None: continue
            clean,parent_i,r=found
            ch=mixed_channels[block]
            rng=np.random.default_rng(np.random.SeedSequence([731121,block,code,r['seed'],ch]))
            physical=list(r['truth'])
            mechanical=[physical[-1]] if code==6 else []
            obs,evt,meta=_integrity_record(clean,code,rng,ch,mechanical)
            truth=([*physical[:-1],evt] if code==6 else [*physical,evt])
            records.append(obs)
            rows.append({'split':'held','block':block,'global_block_index':block,'family':r['family'],'parent':r['family'],'physical_parent_id':f"switch_pair:{r['family']}:{r['arm']}",'arm':f"{r['arm']}_integrity{code}",'view_kind':'integrity_overlay','record_index':len(rows),'parent_record_index':parent_i,'truth':truth,'physical_truth':physical,'condition':r['condition'],'seed':r['seed'],'noise_seed':r['noise_seed'],'overlay':meta,'audit':r['audit']})
    arr=np.stack(records).astype(np.float32) if records else np.empty((0,720,8,5),dtype=np.float32)
    np.save(OUT/'pmu.npy',arr,allow_pickle=False)
    (OUT/'design.json').write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n',encoding='utf8')
    # Exact pre-second pairing is checked on every same-block arm with a shared short primary.
    pre_deltas=[]
    for block,spec in enumerate(primary_specs):
        byarm={r['arm']:r for r in results if r['block']==block}
        if 'short_primary_only' not in byarm: continue
        ref=byarm['short_primary_only']['record']; endpoint=int(spec['onset']+spec['short_duration']+spec['gap'])
        for arm in ('second_fault','second_line','second_torque','second_load'):
            row=byarm.get(arm)
            if row is None: continue
            delta=float(np.max(np.abs(row['record'][:endpoint]-ref[:endpoint])))
            pre_deltas.append({'block':block,'arm':arm,'through_report_exclusive':endpoint,'max_abs_delta':delta})
            if delta>1e-6: raise AssertionError(f'matched records differ before second event in block {block} arm {arm}: {delta}')
    counts={str(c):sum(int(e['code'])==c for row in rows for e in row['truth']) for c in range(1,8)}
    receipt={'status':'complete' if not failed and len(results)==32 else 'partial_with_failed_conditions','scheduled_native_integrations':len(tasks),'attempted_native_integrations':len(tasks),'successful_native_integrations':len(results),'failed_native_integrations':len(failed),'outcome_denominators':{'scheduled_truth_conditions':len(tasks),'successful_full_length_streams':len(results),'failed_conditions':len(failed)},'failed_conditions':failed,'pending_conditions':[],'physical_integration_count':len(results),'raw_record_count':len(rows),'derived_view_count':len(rows)-len(results),'shape':list(arr.shape),'dtype':str(arr.dtype),'class_event_counts':counts,'block_counts':{str(b):sum(int(x['block'])==b for x in rows) for b in range(4)},'arm_counts':{a:sum(r['arm']==a for r in results) for a in ARMS},'pmu_sha256':sha(OUT/'pmu.npy'),'design_sha256':sha(OUT/'design.json'),'protocol_sha256':sha(PROTOCOL),'case_sha256':sha(case),'generator_sha256':sha(Path(__file__)),'frozen_bank_sites':list(BANK_SITES),'frozen_bank_freeze_sha256':sha(FROZEN_BANK/'freeze.json'),'max_matched_pre_intervention_delta':max((x['max_abs_delta'] for x in pre_deltas),default=0.0),'matched_pre_intervention_deltas':pre_deltas,'physical_audit_summary':{'pflow':sum(r['audit'].get('pflow') is True for r in results),'full_24s':sum(r['audit'].get('tds_end_s')==24.0 for r in results),'faults_cleared':sum(r['audit'].get('faults_cleared') is True for r in results),'branches_reconnected':sum(r['audit'].get('branches_reconnected') is True for r in results),'load_restored':sum(r['audit'].get('load_restored') is True for r in results)},'no_model_or_prediction_access':True}
    RECEIPT.write_text(json.dumps(receipt,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in receipt.items() if k not in ('failed_conditions','matched_pre_intervention_deltas')},indent=2),flush=True)
if __name__=='__main__': main()
