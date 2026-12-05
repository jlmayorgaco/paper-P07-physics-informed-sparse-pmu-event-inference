from __future__ import annotations
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import hashlib, json, sys, os
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'simulators'))
import rival_development as base
OUT=ROOT/'output/asset_decision/new/seven/cal'
E=ROOT/'reproducibility/asset_decision'

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    plants=base.setup_runtime()
    import andes, importlib.metadata
    case=Path(andes.get_case('ieee39/ieee39_full.xlsx'))
    cat=plants.andes_catalog(case)
    lines=cat['lines']
    line1=next(x for x in lines if {int(x['a']),int(x['b'])}=={16,17})
    line2=next(x for x in lines if str(x['idx'])!=str(line1['idx']))
    line3=next(x for x in lines if str(x['idx']) not in {str(line1['idx']),str(line2['idx'])})
    load=next(x for x in cat['loads'] if int(x['bus']) not in (29,32))
    # Fully predeclared three histories, three operating points, distinct timing and seeds.
    families=[]
    specs=[('cal-a','fault',32, .93, 280, 300, 470),('cal-b','line',line1,.99, 320, 345, 530),('cal-c','fault',34,1.05, 260, 315, 590)]
    for j,(name,kind,asset,scale,onset,torque_onset,noise) in enumerate(specs):
        primary=({'code':1,'source':f'BUS{asset}','bus':asset,'onset':onset,'end':onset+30,'strength':1.0} if kind=='fault' else
                 {'code':2,'source':str(asset['source']),'line':str(asset['idx']),'a':int(asset['a']),'b':int(asset['b']),'onset':onset,'end':onset+30,'duration':30,'strength':1.0})
        condition={'load_scale':scale}; arms=['quiet','no_second','torque35_lo','torque35_hi','torque36_lo','torque36_hi','load_step','second_fault','second_opening']
        for i,arm in enumerate(arms):
            if arm.startswith('torque35'): bus=35; strength=.089 if arm.endswith('lo') else .110
            elif arm.startswith('torque36'): bus=36; strength=.089 if arm.endswith('lo') else .110
            else: bus=0; strength=0.0
            mapped={'torque35_lo':'torque35_089','torque35_hi':'torque35_110','torque36_lo':'torque36_089','torque36_hi':'torque36_110'}.get(arm,arm)
            families.append((name,kind,dict(primary),dict(condition),arms,i,mapped,bus,strength,torque_onset,noise+100*j+i,noise))
    protocol={'study':'Asset decision held development panel; generation only','source':'native ANDES IEEE-39 full workbook; bayes_v2.plants.simulate_andes_record','case_sha256':sha(case),'generator_sha256':sha(Path(__file__)),
      'andes_version':importlib.metadata.version('andes'),'pmus':list(base.PMUS),'sample_rate_hz':30,'reports':720,'classes':{'1':'cleared fault','2':'line opening cleared/reconnected','3':'generator torque disturbance','4':'load increment','5':'PMU dropout overlay','6':'torque plus integrity overlay','7':'measurement bias overlay'},
      'design':{'families': [{'name':n,'primary':k,'asset':(a if k=='fault' else {'line':str(a['idx']),'source':str(a['source'])}),'load_scale':s,'primary_onset':o,'torque_onset':to,'noise_seed':ns} for n,k,a,s,o,to,ns in specs], 'paired_arms':['quiet','no_second','torque35_lo','torque35_hi','torque36_lo','torque36_hi','load_step','second_fault','second_opening'],'torque_strengths':[.089,.110],'sites':[35,36],'secondary_fault_bus':29,'secondary_line':{'line':str(line2['idx']),'source':str(line2['source'])},'load':{'idx':str(load['idx']),'bus':int(load['bus'])}},
      'fresh_seeds':[{'arm_seed':f[-2],'noise_seed':f[-1]} for f in families], 'parallelism':{'workers':2,'BLAS_threads':1},'scores_access':'No classifier, estimator, fitting, prediction, or scores imported/read.'}
    E.mkdir(parents=True,exist_ok=True); OUT.mkdir(parents=True,exist_ok=True)
    (E/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n',encoding='utf8')
    tasks=[]
    for n,k,p,c,arms,i,arm,bus,strength,onset,seed,noise in families:
        # invoke generator's supported task format
        sec_line=dict(line2)
        if arm.startswith('torque'): pass
        tasks.append(('cal',{'a':0,'b':1,'c':2}[n[-1]],n,arm,p,sec_line,dict(load),c,seed,noise,onset,strength))
    results=[]; failed=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        futs={pool.submit(base._simulate,t):t for t in tasks}
        for f in as_completed(futs):
            try:
                r=f.result(); results.append(r); print('completed',len(results),'/',len(tasks),r['family'],r['arm'],flush=True)
            except Exception as e:
                failed.append({'task':str(futs[f][:4]),'error':repr(e)}); print('FAILED',futs[f][:4],repr(e),flush=True)
    if not results: raise RuntimeError('all native simulations failed')
    results.sort(key=lambda r:(r['block'],r['family'],['quiet','no_second','torque35_089','torque35_110','torque36_089','torque36_110','load_step','second_fault','second_opening'].index(r['arm'])))
    physical=np.stack([r['record'] for r in results]).astype(np.float32)
    design=[]
    for i,r in enumerate(results): design.append({'split':'cal','block':r['block'],'parent':r['family'],'arm':r['arm'],'record_index':i,'truth':r['truth'],'physical_truth':r['truth'],'condition':r['condition'],'seed':r['seed'],'noise_seed':r['noise_seed'],'audit':r['audit']})
    # A subset of quiet and torque arms receives deterministic sensor overlays for classes 5-7.
    import rival_integrity_views as riv
    riv.bootstrap.activate()
    from bayes_v2.plants import _integrity_record
    frames=list(physical); labels=list(design)
    for i,r in enumerate(results):
        codes=[]
        if r['arm']=='quiet': codes=[5,7]
        if r['arm']=='torque35_089': codes=[6]
        for code in codes:
            rng=np.random.default_rng(np.random.SeedSequence([460271, i, code]))
            channel=int(rng.integers(8)); mechanical=[r['truth'][-1]] if code==6 else []
            obs,evt,meta=_integrity_record(r['record'],code,rng,channel,mechanical)
            truth=[*r['truth'][:-1],evt] if code==6 else [evt]
            frames.append(obs); labels.append({**design[i],'record_index':len(frames)-1,'arm':r['arm']+f'_integrity{code}','truth':truth,'overlay':meta})
    np.save(OUT/'pmu.npy',np.stack(frames).astype(np.float32),allow_pickle=False)
    (OUT/'design.json').write_text(json.dumps(labels,indent=2,allow_nan=False)+'\n',encoding='utf8')
    (E/'failed_conditions.json').write_text(json.dumps(failed,indent=2)+'\n',encoding='utf8')
    receipt={'status':'complete' if not failed else 'partial_with_failed_conditions','physical_integrations':len(results),'records_with_overlays':len(frames),'failed_conditions':failed,'record_shape':list(frames[0].shape),'class_counts':{str(c):sum(any(int(e['code'])==c for e in row['truth']) for row in labels) for c in range(1,8)},'array_sha256':sha(OUT/'pmu.npy'),'design_sha256':sha(OUT/'design.json'),'protocol_sha256':sha(E/'protocol.json'),'failed_sha256':sha(E/'failed_conditions.json'),'max_workers':2}
    (E/'results.json').write_text(json.dumps(receipt,indent=2,allow_nan=False)+'\n',encoding='utf8')
    print(json.dumps(receipt,indent=2),flush=True)
if __name__=='__main__': main()

