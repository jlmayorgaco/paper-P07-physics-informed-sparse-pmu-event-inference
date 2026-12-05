from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import hashlib, importlib.metadata, json, os, sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulators'))
import rival_development as base
OUT=ROOT/'output/recovery_return/held'
E=ROOT/'reproducibility/recovery_return'
PROTOCOL=E/'panel_protocol.json'; RECEIPT=E/'panel_receipt.json'
SWITCH=ROOT/'output/switch_pair/held'
SWITCH_PROTOCOL=ROOT/'reproducibility/switch_pair/panel_protocol.json'
SWITCH_RECEIPT=ROOT/'reproducibility/switch_pair/panel_receipt.json'
ARMS=('quiet','short_primary_only','long_clear_control','successive_fault','successive_line','successive_torque','successive_load','additional_site_fault')

def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()
def row_sha(x:np.ndarray)->str:return hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()
def simulate(task):
    os.environ['OPENBLAS_NUM_THREADS']=os.environ['OMP_NUM_THREADS']='1'
    plants=base.setup_runtime()
    block,family,arm,truth,condition,seed,noise_seed=task
    record,audit=plants.simulate_andes_record(truth,condition,seed=seed,noise_seed=noise_seed)
    return {'block':block,'family':family,'arm':arm,'truth':truth,'physical_truth':truth,'condition':condition,'seed':seed,'noise_seed':noise_seed,'audit':audit,'record':record}

def main():
    plants=base.setup_runtime()
    import andes
    from bayes_v2.plants import _integrity_record
    case=Path(andes.get_case('ieee39/ieee39_full.xlsx'))
    catalog=plants.andes_catalog(case); lines=catalog['lines']; loads=catalog['loads']
    def by_ends(a,b):return next(x for x in lines if {int(x['a']),int(x['b'])}=={a,b})
    required_lines={name:next(x for x in lines if str(x['source'])==name) for name in ('LINE1-39','LINE2-3','LINE16-17','LINE1-2')}
    frozen=ROOT/'output/sequential_graph_risk/fault_clearance'
    frozen_receipt=json.loads((frozen/'freeze.json').read_text(encoding='utf8'))
    bank_sites=tuple(int(x) for x in frozen_receipt['sites'])
    if bank_sites!=(8,12,20,26,29,39):raise AssertionError('frozen bank sites changed')
    previous_protocol=json.loads(SWITCH_PROTOCOL.read_text(encoding='utf8'))
    previous_receipt=json.loads(SWITCH_RECEIPT.read_text(encoding='utf8'))
    previous_array=np.load(SWITCH/'pmu.npy',mmap_mode='r',allow_pickle=False)
    previous_design=json.loads((SWITCH/'design.json').read_text(encoding='utf8'))
    previous={'panel':'output/switch_pair/held','array_sha256':sha(SWITCH/'pmu.npy'),'design_sha256':sha(SWITCH/'design.json'),
      'protocol_sha256':sha(SWITCH_PROTOCOL),'receipt_sha256':sha(SWITCH_RECEIPT),'scales':previous_protocol['operating_scales'],
      'onsets':[x['onset'] for x in previous_protocol['blocks']],'short_durations':[x['short_duration'] for x in previous_protocol['blocks']],
      'record_count':int(previous_array.shape[0]),'protocol_study':previous_protocol['study']}
    specs=[
      {'kind':'fault','source':'BUS20','bus':20,'primary_line':None,'onset':118,'short_duration':6,'long_duration':45,'gap':43,'scale':.92,'second_fault_bus':33,'extra_fault_bus':8,'secondary_line':'LINE2-3','torque_bus':35,'torque_amp':.082,'secondary_duration':6,'load_index':0},
      {'kind':'line','source':'LINE1-39','bus':None,'primary_line':required_lines['LINE1-39'],'onset':246,'short_duration':9,'long_duration':45,'gap':57,'scale':.97,'second_fault_bus':20,'extra_fault_bus':12,'secondary_line':'LINE1-2','torque_bus':35,'torque_amp':.116,'secondary_duration':8,'load_index':2},
      {'kind':'fault','source':'BUS33','bus':33,'primary_line':None,'onset':387,'short_duration':13,'long_duration':45,'gap':74,'scale':1.02,'second_fault_bus':20,'extra_fault_bus':29,'secondary_line':'LINE16-17','torque_bus':36,'torque_amp':.082,'secondary_duration':12,'load_index':4},
      {'kind':'line','source':'LINE2-3','bus':None,'primary_line':required_lines['LINE2-3'],'onset':518,'short_duration':16,'long_duration':45,'gap':91,'scale':1.04,'second_fault_bus':33,'extra_fault_bus':39,'secondary_line':'LINE1-39','torque_bus':36,'torque_amp':.116,'secondary_duration':16,'load_index':6}
    ]
    torque_amps=[.082,.116,.082,.116]
    torque_durations=[15,18,21,24]
    tasks=[]; scheduled=[]; block_protocol=[]
    for block,spec in enumerate(specs):
        family=f'return-b{block:02d}'; onset=int(spec['onset']); short_d=int(spec['short_duration']); cond={'load_scale':float(spec['scale'])}
        if spec['kind']=='fault':
            primary={'code':1,'source':spec['source'],'bus':int(spec['bus']),'onset':onset,'end':onset+short_d,'duration':short_d,'strength':1.0}
            long_primary={**primary,'duration':int(spec['long_duration']),'end':onset+int(spec['long_duration'])}
        else:
            line=spec['primary_line'];primary={'code':2,'source':str(line['source']),'line':str(line['idx']),'a':int(line['a']),'b':int(line['b']),'onset':onset,'end':onset+short_d,'duration':short_d,'strength':1.0}
            long_primary={**primary,'duration':int(spec['long_duration']),'end':onset+int(spec['long_duration'])}
        secondary_onset=onset+short_d+int(spec['gap']); secdur=int(spec['secondary_duration'])
        sec_fault={'code':1,'source':f"BUS{spec['second_fault_bus']}",'bus':int(spec['second_fault_bus']),'onset':secondary_onset,'end':secondary_onset+secdur,'duration':secdur,'strength':1.0}
        sl=required_lines[spec['secondary_line']]
        sec_line={'code':2,'source':str(sl['source']),'line':str(sl['idx']),'a':int(sl['a']),'b':int(sl['b']),'onset':secondary_onset,'end':secondary_onset+secdur,'duration':secdur,'strength':1.0}
        torque_duration=torque_durations[block]
        torque={'code':3,'source':f"BUS{spec['torque_bus']}",'bus':int(spec['torque_bus']),'onset':secondary_onset,'end':secondary_onset+torque_duration,'duration':torque_duration,'strength':float(spec['torque_amp'])}
        load=loads[int(spec['load_index'])]
        load_event={'code':4,'source':f"BUS{int(load['bus'])}",'idx':str(load['idx']),'bus':int(load['bus']),'onset':secondary_onset,'end':secondary_onset+torque_duration,'duration':torque_duration,'strength':.08}
        extra_bus=int(spec['extra_fault_bus']); extra_onset=max(75,onset-31)
        extra={'code':1,'source':f'BUS{extra_bus}','bus':extra_bus,'onset':extra_onset,'end':extra_onset+short_d,'duration':short_d,'strength':1.0}
        truths={'quiet':[],'short_primary_only':[primary],'long_clear_control':[long_primary],
          'successive_fault':[primary,sec_fault],'successive_line':[primary,sec_line],
          'successive_torque':[primary,torque],'successive_load':[primary,load_event],
          'additional_site_fault':[extra]}
        seed_base=1_178_000+block*12_000; noise_seed=seed_base+991
        for arm_index,arm in enumerate(ARMS):
            seed=seed_base+arm_index*29
            task=(block,family,arm,truths[arm],cond,seed,noise_seed);tasks.append(task)
            scheduled.append({'block':block,'global_block_index':block,'family':family,'arm':arm,'truth':truths[arm],'condition':cond,'seed':seed,'noise_seed':noise_seed})
        block_protocol.append({'block':block,'family':family,'condition':cond,'primary':primary,'long_clear_control':long_primary,
          'secondary_onset':secondary_onset,'gap_reports_after_clear':spec['gap'],'second_fault':sec_fault,'second_line':sec_line,'torque':torque,'load':load_event,'additional_site_fault':extra,
          'load_restore_expected_report':int(load_event['end'])})
    E.mkdir(parents=True,exist_ok=True);OUT.mkdir(parents=True,exist_ok=True)
    if any(OUT.iterdir()):raise FileExistsError(f'preserving existing held cohort at {OUT}')
    protocol={'study':'Recovery-return new held ANDES development panel','purpose':'Native physical data generation only; no estimator, model, weights, or predictions read.',
      'plant':'Native ANDES IEEE-39 full workbook via bayes_v2.plants.simulate_andes_record','case_sha256':sha(case),'andes_version':importlib.metadata.version('andes'),
      'pmus':list(base.PMUS),'sample_rate_hz':30,'reports':720,'record_shape':[720,8,5],
      'frozen_electrical_bank':{'path':'output/sequential_graph_risk/fault_clearance','sites':list(bank_sites),'freeze_sha256':sha(frozen/'freeze.json'),'bank_site_array_sha256':sha(frozen/'bank/site.npy')},
      'predecessor_panel':previous,'blocks':block_protocol,'scheduled_truth_design':scheduled,'arms':list(ARMS),
      'new_operating_scales':[.92,.97,1.02,1.04],'new_seeds':[x['seed'] for x in scheduled],'timing_and_duration_rule':'Primary onsets [118,246,387,518]; short durations [6,9,13,16]; secondary events begin after post-clear gaps [43,57,74,91]. Long-clear control duration 45 reports. These schedules differ from switch_pair held.',
      'seven_class_plan':{'1':'faults at BUS20/BUS33 plus additional frozen-bank BUS8/12/29/39 and successive faults','2':'primary and successive short line openings with native reclose','3':'successive torque pulses at BUS35/36','4':'successive +8% load step with native restoration','5':'derived PMU dropout with finite mask and verified return','6':'torque plus dropout overlay with finite mask and verified return','7':'derived PMU bias with finite corruption window and return'},
      'overlay_plan':{'class5':'one per block on short_primary_only; fixed rotated channels index [1,3,5,7]','class6':'one per block on successive_torque; fixed rotated channels index [0,2,4,6]','class7':'one per block on successive_load; fixed rotated channels index [2,4,6,0]','seed_rule':'SeedSequence([881007, block, code, physical_seed, channel]); provenance stores parent_record_index and overlay metadata.'},
      'recoveries':'PMU dropout/bias masks end within the 720-report record; verify the affected PMU fields return to the parent record after mask_end/corrupt_end. Load increment restoration is verified from native audit actions at its scheduled end.',
      'parallelism':{'workers':2,'BLAS_threads':1},'no_model_or_prediction_access':True,
      'generator_sha256':sha(Path(__file__))}
    PROTOCOL.write_text(json.dumps(protocol,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print('protocol fixed before run: 32 native integrations',flush=True)
    results=[];failed=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
      futures={pool.submit(simulate,t):t for t in tasks}
      for f in as_completed(futures):
        t=futures[f]
        try:
          r=f.result(); audit=r['audit']
          if not (audit.get('pflow') is True and audit.get('tds_end_s')==24.0 and audit.get('faults_cleared') is True and audit.get('branches_reconnected') is True and audit.get('load_restored') is True):raise ValueError('native physical recovery audit failed')
          results.append(r);print(f"completed {len(results)}/32 block={r['block']} arm={r['arm']}",flush=True)
        except Exception as exc:
          failed.append({'block':t[0],'family':t[1],'arm':t[2],'truth':t[3],'condition':t[4],'seed':t[5],'noise_seed':t[6],'error':repr(exc)})
          print('FAILED',t[0],t[2],repr(exc),flush=True)
    order={a:i for i,a in enumerate(ARMS)};results.sort(key=lambda r:(r['block'],order[r['arm']]))
    records=[];rows=[]
    for i,r in enumerate(results):
      records.append(r['record'])
      rows.append({'split':'held','block':int(r['block']),'global_block_index':int(r['block']),'family':r['family'],'parent':r['family'],
        'physical_parent_id':f"recovery_return:{r['family']}:{r['arm']}",'arm':r['arm'],'view_kind':'native','record_index':i,'parent_record_index':i,
        'truth':r['truth'],'physical_truth':r['truth'],'condition':r['condition'],'seed':r['seed'],'noise_seed':r['noise_seed'],'audit':r['audit']})
    parent_lookup={(r['block'],r['arm']):(r['record'],i,r) for i,r in enumerate(results)}
    overlay_plan=[(5,'short_primary_only',(1,3,5,7)),(6,'successive_torque',(0,2,4,6)),(7,'successive_load',(2,4,6,0))]
    overlay_recovery=[]
    for block in range(4):
      for code,arm,channels in overlay_plan:
        parent=parent_lookup.get((block,arm))
        if parent is None:continue
        clean,parent_index,r=parent;channel=channels[block]
        rng=np.random.default_rng(np.random.SeedSequence([881007,block,code,r['seed'],channel]))
        physical=list(r['truth']);mechanical=[physical[-1]] if code==6 else []
        obs,evt,meta=_integrity_record(clean,code,rng,channel,mechanical)
        truth=([*physical[:-1],evt] if code==6 else [*physical,evt])
        records.append(obs)
        rows.append({'split':'held','block':block,'global_block_index':block,'family':r['family'],'parent':r['family'],
          'physical_parent_id':f"recovery_return:{r['family']}:{arm}",'arm':f'{arm}_integrity{code}','view_kind':'integrity_overlay',
          'record_index':len(rows),'parent_record_index':parent_index,'truth':truth,'physical_truth':physical,'condition':r['condition'],
          'seed':r['seed'],'noise_seed':r['noise_seed'],'overlay':meta,'audit':r['audit']})
        if code in (5,6):
          end=int(meta['mask_end']);channel=int(meta['channel'])
          delta=float(np.max(np.abs(obs[end:,channel,:]-clean[end:,channel,:]))) if end<720 else 0.0
          overlay_recovery.append({'block':block,'code':code,'pmu':f'PMU{base.PMUS[channel]}','return_report':end,'max_abs_post_return_delta':delta})
          if delta>0:raise AssertionError(f'PMU failed to return to parent after dropout at block {block}, code {code}')
        elif code==7:
          end=int(meta['corrupt_end']);channel=int(meta['channel'])
          delta=float(np.max(np.abs(obs[end:,channel,:]-clean[end:,channel,:]))) if end<720 else 0.0
          overlay_recovery.append({'block':block,'code':code,'pmu':f'PMU{base.PMUS[channel]}','return_report':end,'max_abs_post_return_delta':delta})
          if delta>0:raise AssertionError(f'PMU bias failed to return to parent after corruption at block {block}')
    arr=np.stack(records).astype(np.float32)
    np.save(OUT/'pmu.npy',arr,allow_pickle=False)
    (OUT/'design.json').write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n',encoding='utf8')
    # Pair identity and exact common pre-second measurement history.
    deltas=[]
    for block,spec in enumerate(specs):
      byarm={r['arm']:r for r in results if r['block']==block}
      ref=byarm.get('short_primary_only')
      if ref is None:continue
      endpoint=int(spec['onset']+spec['short_duration']+spec['gap'])
      for arm in ('successive_fault','successive_line','successive_torque','successive_load'):
        row=byarm.get(arm)
        if row is None:continue
        delta=float(np.max(np.abs(row['record'][:endpoint]-ref['record'][:endpoint])))
        deltas.append({'block':block,'arm':arm,'through_report_exclusive':endpoint,'max_abs_delta':delta})
        if delta>1e-6:raise AssertionError(f'paired pre-intervention history differs: block {block} arm {arm}: {delta}')
    counts={str(c):sum(int(e['code'])==c for row in rows for e in row['truth']) for c in range(1,8)}
    # Recheck differences against prior cohort without reading any predictions.
    prior_hashes={row_sha(previous_array[i]) for i in range(previous_array.shape[0])}
    new_hashes=[row_sha(r['record']) for r in results]
    exact_duplicate_streams=sum(h in prior_hashes for h in new_hashes)
    conditions_distinct=(set(x['scale'] for x in specs).isdisjoint(set(previous_protocol['operating_scales'])) and
      set(x['onset'] for x in specs).isdisjoint(set(previous['onsets'])) and set(x['short_duration'] for x in specs).isdisjoint(set(previous['short_durations'])))
    if exact_duplicate_streams or not conditions_distinct:raise AssertionError('new cohort not differentiated from switch_pair held conditions/observations')
    load_restore=[]
    for r in results:
      for action in r['audit'].get('load_alter_actions',[]):
        load_restore.append({'block':r['block'],'arm':r['arm'],'device':action.get('device'),'time_s':action.get('time_s'),'value':action.get('value')})
    failed_tasks={(x['block'],x['arm']) for x in failed}
    missing=[f'{b}:{a}' for b in range(4) for a in ARMS if (b,a) not in {(r['block'],r['arm']) for r in results}|failed_tasks]
    receipt={'status':'complete' if not failed and len(results)==32 else 'partial_with_failed_conditions','scheduled_native_integrations':32,'attempted_native_integrations':32,
      'successful_native_integrations':len(results),'failed_native_integrations':len(failed),'failed_conditions':failed,'pending_conditions':missing,
      'outcome_denominators':{'scheduled_truth_conditions':32,'successful_full_length_streams':len(results),'failed_conditions':len(failed),'pending_conditions':len(missing)},
      'physical_integration_count':len(results),'raw_record_count':len(rows),'derived_view_count':len(rows)-len(results),'shape':list(arr.shape),'dtype':str(arr.dtype),
      'class_event_counts_sum_each_event':counts,'arm_counts':{a:sum(r['arm']==a for r in results) for a in ARMS},'block_counts':{str(b):sum(int(x['block'])==b for x in rows) for b in range(4)},
      'pmu_sha256':sha(OUT/'pmu.npy'),'design_sha256':sha(OUT/'design.json'),'protocol_sha256':sha(PROTOCOL),'case_sha256':sha(case),
      'generator_sha256':sha(Path(__file__)),'frozen_bank_sites':list(bank_sites),'frozen_bank_freeze_sha256':sha(frozen/'freeze.json'),
      'switch_pair_comparison':{'predecessor_pmu_sha256':previous['array_sha256'],'predecessor_design_sha256':previous['design_sha256'],'exact_duplicate_native_streams':exact_duplicate_streams,
       'distinct_load_scales_onsets_durations':conditions_distinct,'new_load_scales':[x['scale'] for x in specs],'new_onsets':[x['onset'] for x in specs],'new_durations':[x['short_duration'] for x in specs]},
      'max_matched_pre_intervention_delta':max((x['max_abs_delta'] for x in deltas),default=0.0),'matched_pre_intervention_deltas':deltas,
      'pmu_dropout_and_bias_return_checks':overlay_recovery,'load_return_actions':load_restore,
      'physical_audit_summary':{'pflow':sum(r['audit'].get('pflow') is True for r in results),'full_24s':sum(r['audit'].get('tds_end_s')==24.0 for r in results),
       'faults_cleared':sum(r['audit'].get('faults_cleared') is True for r in results),'branches_reconnected':sum(r['audit'].get('branches_reconnected') is True for r in results),
       'load_restored':sum(r['audit'].get('load_restored') is True for r in results)},'no_model_or_prediction_access':True}
    RECEIPT.write_text(json.dumps(receipt,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in receipt.items() if k not in ('failed_conditions','matched_pre_intervention_deltas','load_return_actions')},indent=2),flush=True)
if __name__=='__main__':main()
