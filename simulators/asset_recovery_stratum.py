from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import hashlib, json, sys, importlib.metadata
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulators'))
import rival_development as base
STRATUM=ROOT/'output/asset_decision/recovery_stratum/seven/cal'
COMBINED=ROOT/'output/asset_decision/combined/seven/cal'
E=ROOT/'reproducibility/asset_decision/recovery_stratum'

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    plants=base.setup_runtime()
    import andes
    case=Path(andes.get_case('ieee39/ieee39_full.xlsx')); catalog=plants.andes_catalog(case)
    lines=catalog['lines']; loads=catalog['loads']
    previous_primary={16,17}; previous_secondary={1,2}
    line=next(x for x in lines if {int(x['a']),int(x['b'])} not in (previous_primary,previous_secondary))
    load=next(x for x in loads if int(x['bus']) not in (29,32))
    specs=[
      {'family':'recovery-short-fault','primary_kind':'cleared_fault','primary':{'code':1,'source':'BUS32','bus':32,'onset':210,'end':220,'duration':10,'strength':1.0},'load_scale':.95,'secondary_onset':310,'seed_base':941200,'noise_seed':941299},
      {'family':'recovery-short-line','primary_kind':'reconnected_line_opening','primary':{'code':2,'source':str(line['source']),'line':str(line['idx']),'a':int(line['a']),'b':int(line['b']),'onset':380,'end':390,'duration':10,'strength':1.0},'load_scale':1.00,'secondary_onset':490,'seed_base':941700,'noise_seed':941799}
    ]
    torque=[('torque35_lo',35,.089,0),('torque35_hi',35,.110,2),('torque36_lo',36,.089,4),('torque36_hi',36,.110,6)]
    arms=['quiet','no_second',*[x[0] for x in torque],'load_step','second_fault','second_opening']
    protocol={'study':'Predeclared held development recovery stratum; native ANDES generation only','case_sha256':sha(case),'generator_sha256':sha(Path(__file__)),'andes_version':importlib.metadata.version('andes'),'pmus':list(base.PMUS),'reports':720,'sample_rate_hz':30,
      'families':specs,'arms':arms,'torque_crossing':[{'arm':a,'bus':b,'strength':s,'mixed_pmu_channel_index':ch,'mixed_pmu':f'PMU{base.PMUS[ch]}'} for a,b,s,ch in torque],
      'secondary_timing_rule':'All secondary physical events begin 90 reports after primary end in family 1, 100 reports after primary end in family 2. No secondary begins before the primary end.',
      'secondary_line':{'line':str(line['idx']),'source':str(line['source']),'a':int(line['a']),'b':int(line['b']),'distinct_from_previous_panel_assets':True},
      'load':{'idx':str(load['idx']),'bus':int(load['bus'])},'seed_rule':'Family seed bases 941200/941700; arm seed seed_base + predeclared arm index; noise seeds fixed per family.',
      'parallelism':{'workers':2,'BLAS_threads':1},'access':'No classifier, estimator, fitting, prediction, or score files accessed.'}
    E.mkdir(parents=True,exist_ok=True); STRATUM.mkdir(parents=True,exist_ok=True); COMBINED.mkdir(parents=True,exist_ok=True)
    (E/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n',encoding='utf8')
    tasks=[]; arm_order={a:i for i,a in enumerate(arms)}
    for fam_i,fam in enumerate(specs):
      condition={'load_scale':fam['load_scale']}; primary=fam['primary']
      for arm_i,arm in enumerate(arms):
        strength=next((s for a,b,s,ch in torque if a==arm),0.0)
        seed=fam['seed_base']+arm_i
        tasks.append(('cal',fam_i,fam['family'],arm,dict(primary),dict(line),dict(load),condition,seed,fam['noise_seed'],fam['secondary_onset'],strength))
    results=[]; failed=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
      futures={pool.submit(base._simulate,t):t for t in tasks}
      for f in as_completed(futures):
        task=futures[f]
        try:
          r=f.result()
          # Certify temporal separation and event clear before any output row is accepted.
          primary_end=int(r['truth'][0]['end']) if r['truth'] else 0
          secondary=[e for e in r['truth'] if int(e['code']) in (1,2,3,4) and int(e['onset'])!=int(r['truth'][0]['onset'])]
          for e in secondary:
            if int(e['onset']) < primary_end+90: raise ValueError('secondary event violates predeclared post-clear gap')
          results.append(r); print('completed',len(results),'/',len(tasks),r['family'],r['arm'],flush=True)
        except Exception as e:
          failed.append({'family':task[2],'arm':task[3],'seed':task[8],'error':repr(e)}); print('FAILED',task[2],task[3],repr(e),flush=True)
    results.sort(key=lambda r:(r['block'],arm_order[r['arm']]))
    raw=[]; design=[]
    for i,r in enumerate(results):
      raw.append(r['record'])
      design.append({'split':'cal','source_stratum':'recovery','global_block_index':int(r['block']),'parent_physical_id':f"recovery:{r['family']}",'family':r['family'],'arm':r['arm'],'record_index':i,'truth':r['truth'],'physical_truth':r['truth'],'condition':r['condition'],'seed':r['seed'],'noise_seed':r['noise_seed'],'audit':r['audit']})
    import rival_integrity_views as riv
    riv.bootstrap.activate()
    from bayes_v2.plants import _integrity_record
    pmu_channel={a:ch for a,b,s,ch in torque}; overlays=[]
    for i,r in enumerate(results):
      if r['arm'] not in pmu_channel: continue
      channel=pmu_channel[r['arm']]
      rng=np.random.default_rng(np.random.SeedSequence([771090,int(r['block']),int(channel),int(r['seed'])]))
      obs,evt,meta=_integrity_record(r['record'],6,rng,channel,[r['truth'][-1]])
      overlays.append((obs,{**design[i],'record_index':-1,'arm':r['arm']+'_mixed_class6','truth':[*r['truth'][:-1],evt],'overlay':meta,'matched_clean_record_local':i}))
    for obs,row in overlays: raw.append(obs); design.append(row)
    np.save(STRATUM/'pmu.npy',np.stack(raw).astype(np.float32),allow_pickle=False)
    (STRATUM/'design.json').write_text(json.dumps(design,indent=2,allow_nan=False)+'\n',encoding='utf8')
    for i,row in enumerate(design): row['record_index']=i; row['global_record_index']=-1
    (STRATUM/'design.json').write_text(json.dumps(design,indent=2,allow_nan=False)+'\n',encoding='utf8')
    (E/'failed_conditions.json').write_text(json.dumps(failed,indent=2)+'\n',encoding='utf8')
    receipt={'status':'complete' if not failed else 'partial_with_failed_conditions','scheduled_integrations':len(tasks),'successful_integrations':len(results),'mixed_overlays':len(overlays),'records':len(raw),'failed_conditions':failed,'class_event_counts':{str(c):sum(int(e['code'])==c for row in design for e in row['truth']) for c in range(1,8)},'shape':list(raw[0].shape),'array_sha256':sha(STRATUM/'pmu.npy'),'design_sha256':sha(STRATUM/'design.json'),'protocol_sha256':sha(E/'protocol.json'),'failed_sha256':sha(E/'failed_conditions.json')}
    (E/'results.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf8')
    # Merge original panel (read-only) and new recovery stratum with unambiguous global record/block IDs.
    old=ROOT/'output/asset_decision/new/seven/cal'; oldx=np.load(old/'pmu.npy',mmap_mode='r'); oldd=json.loads((old/'design.json').read_text(encoding='utf8'))
    newx=np.load(STRATUM/'pmu.npy',mmap_mode='r'); newd=json.loads((STRATUM/'design.json').read_text(encoding='utf8'))
    merged=[]
    for source,rows,offset,block_offset in [('initial',oldd,0,0),('recovery',newd,len(oldd),3)]:
      for local,row in enumerate(rows):
        row=dict(row); row['source_stratum']=source; row['local_record_index']=local; row['global_record_index']=offset+local; row['record_index']=offset+local
        if source=='initial': row['global_block_index']=int(row.get('block',0))
        else: row['global_block_index']=block_offset+int(row['global_block_index'])
        row['parent_physical_id']=f"{source}:{row.get('parent_physical_id',row.get('parent',row.get('family')))}"
        merged.append(row)
    np.save(COMBINED/'pmu.npy',np.concatenate([np.asarray(oldx),np.asarray(newx)],axis=0).astype(np.float32),allow_pickle=False)
    (COMBINED/'design.json').write_text(json.dumps(merged,indent=2,allow_nan=False)+'\n',encoding='utf8')
    counts={str(c):sum(int(e['code'])==c for row in merged for e in row['truth']) for c in range(1,8)}
    comb={'status':receipt['status'],'rows':len(merged),'initial_rows':len(oldd),'recovery_rows':len(newd),'shape':[len(merged),720,8,5],'class_event_counts_sum_each_event':counts,'failed_conditions_file':'reproducibility/asset_decision/recovery_stratum/failed_conditions.json','stratum_receipt_sha256':sha(E/'results.json'),'initial_array_sha256':sha(old/'pmu.npy'),'initial_design_sha256':sha(old/'design.json'),'recovery_array_sha256':sha(STRATUM/'pmu.npy'),'recovery_design_sha256':sha(STRATUM/'design.json'),'combined_array_sha256':sha(COMBINED/'pmu.npy'),'combined_design_sha256':sha(COMBINED/'design.json'),'protocol_sha256':sha(E/'protocol.json')}
    (E/'combined_receipt.json').write_text(json.dumps(comb,indent=2)+'\n',encoding='utf8')
    print(json.dumps(comb,indent=2),flush=True)
if __name__=='__main__': main()
