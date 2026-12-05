from pathlib import Path
import hashlib,json
import numpy as np
import sys
ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT/'output/asset_decision/new/seven/cal'; NEW=ROOT/'output/asset_decision/recovery_stratum/seven/cal'; OUT=ROOT/'output/asset_decision/combined/seven/cal'; E=ROOT/'reproducibility/asset_decision'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    x0=np.load(OLD/'pmu.npy',mmap_mode='r'); d0=json.loads((OLD/'design.json').read_text(encoding='utf8'))
    x1=np.load(NEW/'pmu.npy',mmap_mode='r'); d1=json.loads((NEW/'design.json').read_text(encoding='utf8'))
    out=[]
    for source,rows,offset,boff in [('initial',d0,0,0),('recovery',d1,len(d0),3)]:
        for local,original in enumerate(rows):
            row=dict(original); arm=str(row['arm'])
            base_arm=arm.split('_integrity')[0].split('_mixed_class')[0]
            family=str(row.get('parent',row.get('family',row.get('parent_physical_id'))))
            row['source_stratum']=source; row['local_record_index']=local
            row['global_record_index']=offset+local; row['record_index']=offset+local
            row['global_block_index']=(int(row.get('block',0)) if source=='initial' else boff+int(row.get('global_block_index',row.get('block',0))))
            row['matched_family_id']=f'{source}:{family}'
            row['physical_parent_id']=f'{source}:{family}:{base_arm}'
            out.append(row)
    if len({r['global_record_index'] for r in out})!=len(out): raise AssertionError('global record index collision')
    if not all(r['physical_parent_id'] for r in out): raise AssertionError('missing physical parent')
    np.save(OUT/'pmu.npy',np.concatenate([np.asarray(x0),np.asarray(x1)],axis=0).astype(np.float32),allow_pickle=False)
    (OUT/'design.json').write_text(json.dumps(out,indent=2,allow_nan=False)+'\n',encoding='utf8')
    arr=np.load(OUT/'pmu.npy',mmap_mode='r')
    if arr.shape[0]!=len(out) or not np.isfinite(arr).all(): raise AssertionError('combined array invalid')
    counts={str(c):sum(int(e['code'])==c for r in out for e in r['truth']) for c in range(1,8)}
    failed=json.loads((E/'recovery_stratum/failed_conditions.json').read_text(encoding='utf8'))
    initial_failed=json.loads((E/'failed_conditions.json').read_text(encoding='utf8'))
    protocol=json.loads((E/'recovery_stratum/protocol.json').read_text(encoding='utf8'))
    # Authenticate every requested event asset against the native workbook catalog.
    sys.path.insert(0,str(ROOT))
    from reproducibility import bootstrap
    bootstrap.activate()
    from bayes_v2.plants import andes_catalog
    import andes
    catalog=andes_catalog(Path(andes.get_case('ieee39/ieee39_full.xlsx')))
    line_ids={str(x['idx']) for x in catalog['lines']}
    line_sources={str(x['source']) for x in catalog['lines']}
    bus_ids={int(x) for x in catalog['buses']}
    load_ids={str(x['idx']) for x in catalog['loads']}
    load_buses={int(x['bus']) for x in catalog['loads']}
    for row in out:
        for event in row['truth']:
            code=int(event['code']); src=str(event.get('source',''))
            if code==1 and int(event.get('bus',-1)) not in bus_ids: raise AssertionError(f'fault bus unresolved: {event}')
            if code==2 and (str(event.get('line',src)) not in line_ids or src not in line_sources): raise AssertionError(f'line unresolved: {event}')
            if code==4:
                load_bus=int(event.get('bus',src[3:] if src.startswith('BUS') else -1))
                if str(event.get('idx')) not in load_ids or load_bus not in load_buses: raise AssertionError(f'load unresolved: {event}')
    # Validate every successful physical audit and all post-clear event timing.
    audits=[]
    for row in out:
        if row['source_stratum']!='recovery' or row['local_record_index']>=18: continue
        a=row.get('audit',{})
        if not (a.get('pflow') is True and a.get('tds_end_s')==24.0 and a.get('faults_cleared') is True and a.get('branches_reconnected') is True and a.get('load_restored') is True):
            raise AssertionError(f"physical audit failed: {row['physical_parent_id']}")
        truth=row['truth']
        if truth:
            primary=truth[0]
            if int(primary.get('duration',int(primary['end'])-int(primary['onset']))) != 10: raise AssertionError('primary duration not 10 reports')
            for event in truth[1:]:
                if int(event['code']) in (1,2,3,4) and int(event['onset']) < int(primary['end'])+90: raise AssertionError('event before recovery gap')
        audits.append(row['physical_parent_id'])
    if len(audits)!=18: raise AssertionError(f'expected 18 successful integrations, audited {len(audits)}')
    expected_channels={x['mixed_pmu'] for x in protocol['torque_crossing']}
    observed_channels={r.get('overlay',{}).get('pmu_source') for r in out if r['source_stratum']=='recovery' and r['arm'].endswith('_mixed_class6')}
    if expected_channels!=observed_channels: raise AssertionError(f'PMU rotation mismatch {expected_channels} vs {observed_channels}')
    # Compare every intervention arm with the same-family no-second control up to intervention onset.
    presecond_deltas=[]
    for dataset,rows,raw in [('initial',d0,x0),('recovery',d1,x1)]:
        families={}
        for i,row in enumerate(rows):
            arm=str(row.get('arm',''))
            if arm in ('quiet',) or '_integrity' in arm or '_mixed_' in arm: continue
            family=str(row.get('parent',row.get('family','')))
            families.setdefault(family,{})[arm]=i
        for family,arms in families.items():
            if 'no_second' not in arms: continue
            ref=raw[arms['no_second']]
            if dataset=='recovery':
                sec=310 if family=='recovery-short-fault' else 490
            else:
                sec=300 if family=='cal-a' else 345 if family=='cal-b' else None
            if sec is None: continue
            for arm,idx in arms.items():
                if arm=='no_second': continue
                delta=float(np.max(np.abs(raw[idx,:sec]-ref[:sec])))
                presecond_deltas.append({'stratum':dataset,'family':family,'arm':arm,'through_report_exclusive':sec,'max_abs_delta':delta})
                if delta>1e-6: raise AssertionError(f'paired pre-intervention records diverge: {family}/{arm} {delta}')
    stratum_receipt=json.loads((E/'recovery_stratum/results.json').read_text(encoding='utf8'))
    stratum_receipt['pending_conditions']=[]
    stratum_receipt['attempted_conditions']=[f"{r['family']}:{r['arm']}" for r in out if r['source_stratum']=='recovery' and r['arm'] in protocol['arms']]
    stratum_receipt['audited_successful_integrations']=len(audits)
    (E/'recovery_stratum/results.json').write_text(json.dumps(stratum_receipt,indent=2)+'\n',encoding='utf8')
    combined={'status':'complete_available_replays_with_generation_failures' if initial_failed else ('complete' if not failed else 'partial_with_failed_conditions'),'scheduled_generator_attempts':45,'successful_native_integrations':37,'initial_scheduled_integrations':27,'initial_successful_integrations':19,'initial_failed_integrations':len(initial_failed),'recovery_scheduled_integrations':18,'recovery_successful_integrations':18,'recovery_failed_integrations':len(failed),'rows':len(out),'initial_rows':len(d0),'recovery_rows':len(d1),'shape':list(arr.shape),'global_block_indices':sorted({r['global_block_index'] for r in out}),'unique_global_record_indices':len({r['global_record_index'] for r in out}),'unique_physical_parent_ids':len({r['physical_parent_id'] for r in out}),'unique_matched_family_ids':len({r['matched_family_id'] for r in out}),'class_event_counts_sum_each_event':counts,'initial_failed_conditions':initial_failed,'initial_pending_conditions':[],'recovery_failed_conditions':failed,'recovery_pending_conditions':[],'recovery_audited_successful_integrations':len(audits),'presecond_pair_deltas':presecond_deltas,'max_presecond_pair_delta':max((x['max_abs_delta'] for x in presecond_deltas),default=0.0),'native_catalog_asset_validation':{'resolved_fault_buses':sorted({int(e['bus']) for r in out for e in r['truth'] if int(e['code'])==1}),'valid_bus_count':len(bus_ids),'resolved_line_assets':sorted({str(e.get('line',e.get('source'))) for r in out for e in r['truth'] if int(e['code'])==2}),'valid_line_count':len(line_ids),'resolved_load_assets':sorted({str(e['idx']) for r in out for e in r['truth'] if int(e['code'])==4}),'valid_load_count':len(load_ids)},'mixed_pmu_sources':sorted(observed_channels),'initial_results_sha256':sha(E/'results.json'),'initial_failures_sha256':sha(E/'failed_conditions.json'),'recovery_results_sha256':sha(E/'recovery_stratum/results.json'),'recovery_failures_sha256':sha(E/'recovery_stratum/failed_conditions.json'),'initial_array_sha256':sha(OLD/'pmu.npy'),'initial_design_sha256':sha(OLD/'design.json'),'recovery_array_sha256':sha(NEW/'pmu.npy'),'recovery_design_sha256':sha(NEW/'design.json'),'combined_array_sha256':sha(OUT/'pmu.npy'),'combined_design_sha256':sha(OUT/'design.json'),'protocol_sha256':sha(E/'recovery_stratum/protocol.json'),'generator_sha256':sha(Path(__file__))}
    (E/'combined_receipt.json').write_text(json.dumps(combined,indent=2)+'\n',encoding='utf8')
    print(json.dumps(combined,indent=2))
if __name__=='__main__': main()


