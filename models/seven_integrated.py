"""Whole-record calibrated forcing bank and bounded seven-class history inference."""
from dataclasses import dataclass

import numpy as np
from scipy.special import log_ndtr,logsumexp
from scipy.stats import multivariate_normal
from scipy.integrate import quad
from scipy.optimize import minimize_scalar

from models.forensic_sweep import FullRecord,Forcing,GaussianSweep,inputs,leaders
from models.iekf_grid import DURATION,PMUS
from models.iekf_reader import diff,episodes,SEPARATION
from models.phase_signature import signature,score


def event_signature(reports,start,end):
    """Remove the measured common angular drift before source comparison."""
    before=48
    window=reports[start-before:end+60]
    if start<before or len(window)!=before+end-start+60:
        raise ValueError("incomplete common-frequency prefix")
    available=(window[:,:,4]==1).all(axis=0)
    if available.sum()<3:
        raise ValueError("insufficient complete source channels")
    from models.physical_profile import CHANNEL_SCALE
    values=window[:,:,:4].reshape(-1,32).astype(float)
    values=diff(values,values[before-1])
    values[:,1::4]=np.unwrap(values[:,1::4],axis=0)
    values[:,3::4]=np.rad2deg(np.unwrap(np.deg2rad(values[:,3::4]),axis=0))
    time=np.arange(len(values))-before
    design=np.column_stack((np.ones(len(values)),time))
    coefficient=np.linalg.lstsq(design[:before],values[:before],rcond=None)[0]
    omega=coefficient[1,1::4][available].mean()
    coefficient[1]=0.
    coefficient[1,1::4]=omega
    coefficient[1,3::4]=np.rad2deg(omega)
    values=(values-design@coefficient)/CHANNEL_SCALE
    duration=end-start
    active=np.concatenate([v.mean(axis=0) for v in np.array_split(values[before:before+duration],3)])/np.sqrt(96.)
    recovery=np.concatenate([v.mean(axis=0) for v in np.split(values[before+duration:],6)])/np.sqrt(192.)
    return np.r_[active,recovery],np.tile(np.repeat(available,4),9)


def positive_log_mass(mean,covariance):
    mass=multivariate_normal.cdf(mean,mean=np.zeros(2),cov=covariance,
        maxpts=1000000,abseps=1e-9,releps=1e-9,rng=np.random.default_rng(0))
    if np.isfinite(mass) and mass>1e-10:
        return float(np.log(mass))
    sd=np.sqrt(np.diag(covariance))
    rho=float(np.clip(covariance[0,1]/np.prod(sd),-1+1e-12,1-1e-12))
    lower=-mean[0]/sd[0]
    a=mean[1]/sd[1]
    conditional=np.sqrt(1-rho*rho)
    def kernel(t):
        return -.5*t*t-.5*np.log(2*np.pi)+log_ndtr((a+rho*t)/conditional)
    upper=max(lower+40.,40.,2*abs(a)+40.)
    optimum=minimize_scalar(lambda t:-kernel(t),bounds=(lower,upper),method="bounded")
    mode=max((lower,float(optimum.x)),key=kernel)
    peak=kernel(mode)
    width=min(1.,1/max(1.,abs(mode)),conditional/max(.01,abs(rho)))
    def integrand(u,sign):
        t=mode+sign*width*u
        return 0. if t<lower else np.exp(kernel(t)-peak)
    integral=sum(quad(lambda u:integrand(u,sign),0.,np.inf,epsabs=1e-10,limit=200)[0]
                 for sign in (-1.,1.))
    if integral<=0 or not np.isfinite(integral):
        raise ArithmeticError("positive Gaussian quadrant integration failed")
    return float(peak+np.log(width*integral))


def amplitude_evidence(u,gram,precision=4.):
    """Integrate independent N(1,.5²) amplitudes truncated to the positive orthant."""
    n=len(u)
    if n==0:
        return 0.,np.empty(0)
    h=gram+precision*np.eye(n)
    covariance=np.linalg.inv(h)
    mean=covariance@(u+precision)
    if n==1:
        log_mass=float(log_ndtr(mean[0]/np.sqrt(covariance[0,0])))
    else:
        log_mass=positive_log_mass(mean,covariance)
    value=(-.5*n*precision+.5*(u+precision)@mean+.5*n*np.log(precision)
           -.5*np.linalg.slogdet(h)[1]+log_mass-n*log_ndtr(np.sqrt(precision)))
    return float(value),mean


def native_groups(full,step_bank,torque_bank,fault_bank,pulse_bank=None):
    """Calibrate affine output forcings from existing, archived nominal responses."""
    reader=full.reader
    grid=reader.grid
    length=54
    steps={}
    for bank in (step_bank,torque_bank):
        for code,site,response,valid in zip(bank["codes"],bank["sites"],bank["response"],bank["valid_reports"],strict=True):
            if int(code)==2:
                i,j=map(int,str(site)[4:].split("-"));key=(2,min(i,j),max(i,j))
            else:
                bus=int(str(site)[3:]);key=(int(code),bus,bus)
            if valid>=4:
                steps[key]=np.asarray(response[:int(valid)]).reshape(int(valid),32)
    groups=[]
    audit=[]
    for code in (1,2,3,4,7):
        keys=[key for key in reader.templates if key[0]==code]
        direct=np.zeros((length,32,len(keys)))
        inputs=np.zeros((length,40,len(keys)))
        for column,key in enumerate(keys):
            duration=DURATION[code]
            active=grid.mode(key)
            state=grid.x0.copy()
            physical=[]
            persistent=[]
            step_state=grid.x0.copy()
            for age in range(length):
                mode=active if age<duration else reader.normal
                physical.append(diff(grid.measure(state,mode)[0],reader.y0))
                state=grid.step(state,mode)[0]
                persistent.append(diff(grid.measure(step_state,active)[0],reader.y0))
                step_state=grid.step(step_state,active)[0]
            physical=np.array(physical)
            continuation=state-grid.x0
            tail=None
            if code==1:
                direct[:,:,column]=fault_bank[key[1]][:length]
                tail=fault_bank[key[1]][length:]
                origin="archived single-pulse native fault"
            elif pulse_bank is not None and key in pulse_bank:
                direct[:,:,column]=pulse_bank[key][:length]
                tail=pulse_bank[key][length:]
                origin="archived isolated native pulse including clearance"
            elif key in steps:
                native=steps[key]
                count=min(len(native),length)
                delta=native[:count]-np.array(persistent)[:count]
                delta=np.vstack((delta,np.repeat(delta[-1:],length-count,axis=0)))
                corrected=physical+delta
                corrected[duration:]-=delta[:-duration]
                direct[:,:,column]=corrected
                origin="physical pulse plus native step-discrepancy on/off"
            else:
                direct[:,:,column]=physical
                origin="physical fallback or instrument model"
            if tail is not None and len(tail):
                # Fit the continuation state to future calibration reports. This
                # transfers the free response to the grid dynamics after the
                # finite direct forcing, avoiding an artificial cutoff event.
                state_scale=np.repeat([.1,.003,.1,.05],grid.g)
                transfer=np.eye(40)
                observability=[]
                for _ in range(len(tail)):
                    observability.append((full.C@transfer)*state_scale)
                    transfer=full.A@transfer
                design=np.vstack(observability)/np.tile(reader.sd,len(tail))[:,None]
                target=tail.reshape(-1)/np.tile(reader.sd,len(tail))
                coefficient=np.linalg.lstsq(np.vstack((design,np.eye(40))),
                    np.r_[target,np.zeros(40)],rcond=None)[0]
                continuation=state_scale*coefficient
            inputs[-1,:,column]=continuation
            audit.append(dict(key=list(key),origin=origin))
        groups.append(Forcing(keys,inputs,direct))
    return groups,audit


@dataclass
class SevenIntegrated:
    full: FullRecord
    groups: list
    fault_signatures: np.ndarray
    fault_threshold: float
    event_signatures: dict | None = None

    def localize_event(self,reports,call):
        if call["code"]==1:
            return self.localize_fault(reports,call)
        code=3 if call["code"]==6 else call["code"]
        if code not in (2,3,4) or not self.event_signatures or code not in self.event_signatures:
            return call
        keys,bank=self.event_signatures[code]
        best=None
        for offset in range(-4,5):
            start=call["onset"]+offset
            end=start+DURATION[code]
            try:
                z,valid=event_signature(reports,start,end)
            except ValueError:
                continue
            # Both signatures and observations use the same measured coordinates.
            a=bank[:,valid];v=z[valid]
            boundary=int(valid[:96].sum())
            from models.phase_signature import positive_projection
            left,_=positive_projection(a[:,:boundary],v[:boundary])
            right,_=positive_projection(a[:,boundary:],v[boundary:])
            costs=left+right
            index=int(costs.argmin())
            option=(float(costs[index]),abs(offset),offset,index,costs)
            if best is None or option[:3]<best[:3]:
                best=option
        if best is None:
            return call|dict(location_status="insufficient channels for calibrated class signature")
        _,_,offset,index,costs=best
        _,i,j=keys[index]
        order=np.argsort(costs,kind="stable")[:2]
        return call|dict(i=int(i),j=int(j),location_status="conditional class-calibrated source",
            source_registration_onset=call["onset"]+offset,
            location_ranked_assets=[list(keys[q][1:]) for q in order],location_costs=costs.tolist())

    def localize_fault(self,reports,call):
        t=call["onset"]
        lo=max(0,t-15)
        hi=min(len(reports),t+100)
        from models.research_switch_location import SwitchLocation
        detector=SwitchLocation(self.full.reader.grid)
        found=detector.read(reports[lo:hi])
        if not found["detected"] or abs(found["start"]+lo-t)>8:
            return call|dict(location_status="boundary unavailable",location_set=[call["i"]])
        try:
            z=signature(reports,found["start"]+lo,found["end"]+lo)
            costs,amplitude=score(self.fault_signatures,z,"split")
        except ValueError as exc:
            return call|dict(location_status=str(exc),location_set=[call["i"]])
        winner=int(costs.argmin()+1)
        sites=(np.flatnonzero(costs-costs.min()<=self.fault_threshold)+1).tolist()
        return call|dict(i=winner,j=winner,location_set=sites,location_status="source calibrated",
            location_costs=costs.tolist(),amplitudes=amplitude[winner-1].tolist())

    def infer(self,reports):
        data=inputs(self.full.reader,reports)
        first,y,mask,sd,scale,gaps=data
        reader=self.full.reader
        sweep=GaussianSweep(self.full.A,self.full.C,reader.p0,reader.q,sd,scale,diff(y,reader.y0),mask)
        linear=sweep.linear(sweep.e,self.groups)
        quadratic=[sweep.quadratic(g) for g in self.groups]
        tables=[]
        for u,v in zip(linear,quadratic,strict=True):
            h=v+4.
            mean=(u+4.)/h
            tables.append(-2.+.5*(u+4.)*mean+.5*np.log(4./h)
                          +log_ndtr(mean*np.sqrt(h))-log_ndtr(2.))
        indices={key:(j,i) for j,g in enumerate(self.groups) for i,key in enumerate(g.keys)}
        seeds={(t,key) for _,t,key in leaders(tables,self.groups,per_family=3)}
        signatures={}
        def get(event):
            if event not in signatures:
                group,col=indices[event[1]]
                signatures[event]=sweep.signature(event[0],self.groups[group],col)
            return signatures[event]
        histories={()}
        # Compare all sources at each class-specific leading time. Time proposals
        # are screened, while source alternatives at those times remain complete.
        for t,key in seeds:
            histories.update(((t,rival),) for rival in indices if rival[0]==key[0])
        for gap in gaps:
            for delta in (-8,-4,0,4,8):
                onset=gap["onset"]-first+delta
                if 0<=onset<len(y):
                    histories.update(((onset,key),) for key in indices if key[0]==3)
        for event in sorted(seeds):
            group,col=indices[event[1]]
            amplitude=max(0.,(linear[group][event[0],col]+4.)/(quadratic[group][event[0],col]+4.))
            cross=sweep.linear(get(event),self.groups)
            conditional=[]
            for u,v,c in zip(linear,quadratic,cross,strict=True):
                shifted=u-amplitude*c
                h=v+4.;mean=(shifted+4.)/h
                conditional.append(-2.+.5*(shifted+4.)*mean+.5*np.log(4./h)
                                   +log_ndtr(mean*np.sqrt(h))-log_ndtr(2.))
            for _,time,key in leaders(conditional,self.groups,excluded=event,per_family=1):
                histories.add(tuple(sorted((event,(time,key)))))
        penalty=np.log(len(y)*len(indices))
        def make_row(history):
            us=[]
            gram=np.zeros((len(history),len(history)))
            for a,event in enumerate(history):
                group,col=indices[event[1]]
                us.append(linear[group][event[0],col])
                gram[a,a]=quadratic[group][event[0],col]
                for b in range(a):
                    left,right=get(event),get(history[b])
                    value=np.sum(left*(sweep.prec@right[...,None])[...,0])
                    gram[a,b]=gram[b,a]=value
            evidence,amplitudes=amplitude_evidence(np.array(us),gram)
            rows=[dict(onset=t+first,key=list(key)) for t,key in history]
            calls=episodes(rows,gaps)
            return dict(history=rows,calls=calls,log_weight=evidence-len(history)*penalty,
                amplitude_location=amplitudes.tolist())
        affine=[make_row(history) for history in sorted(histories)]
        # Preserve the original reader's registered separated-pulse domain. A
        # nearby availability gap still pairs with torque through episodes().
        affine=[row for row in affine if len(row["history"])<2 or
                abs(row["history"][1]["onset"]-row["history"][0]["onset"])>=SEPARATION]
        families={}
        for row in affine:
            family=tuple(sorted(c["key"][0] for c in row["history"]))
            families.setdefault(family,[]).append(row)
        selected={}
        for family,rows in families.items():
            ranked=sorted(rows,key=lambda r:-r["log_weight"])
            for row in ranked[:2]:
                history=tuple((c["onset"]-first,tuple(c["key"])) for c in row["history"])
                selected[history]=row
            if 3 in family:
                row=ranked[0]
                history=tuple((c["onset"]-first,tuple(c["key"])) for c in row["history"])
                for position,(t,key) in enumerate(history):
                    if key[0]==3:
                        for alternative in indices:
                            if alternative[0]==3:
                                rival=tuple(sorted(history[:position]+((t,alternative),)+history[position+1:]))
                                selected[rival]=make_row(rival)
        for gap in gaps:
            nearby=[row for row in affine if len(row["history"])==1 and
                    row["history"][0]["key"][0]==3 and
                    abs(row["history"][0]["onset"]-gap["onset"])<=8]
            if nearby:
                row=max(nearby,key=lambda r:r["log_weight"])
                t=row["history"][0]["onset"]-first
                for key in indices:
                    if key[0]==3:
                        selected[((t,key),)]=make_row(((t,key),))
        # Switching nonlinear replay distinguishes a new intervention from the
        # state-dependent clearance of the previous topology change.
        state=(reader.grid.x0.copy(),reader.p0.copy())
        null=0.
        prefix=[(*state,null)]
        for k in range(len(y)):
            state,inc=reader.advance(state,y[k],mask[k],sd,reader.normal,scale[k])
            null+=inc
            prefix.append((*state,null))
        ledger=[]
        rejected=[]
        for history,row in sorted(selected.items()):
            try:
                value=self.full.replay(history,True,data,prefix)-null-len(history)*penalty
                if not np.isfinite(value):
                    raise ArithmeticError("nonfinite switching evidence")
                row["affine_log_weight"]=row["log_weight"]
                row["log_weight"]=float(value)
                row["calls"]=[self.localize_event(reports,c) for c in row["calls"]]
                ledger.append(row)
            except (ArithmeticError,ValueError,np.linalg.LinAlgError) as exc:
                rejected.append(dict(history=row["history"],failure=repr(exc)))
        if not ledger:
            raise ArithmeticError("no switching hypothesis could be evaluated")
        weights=np.array([r["log_weight"] for r in ledger])
        if not np.isfinite(weights).all():
            raise ArithmeticError("nonfinite integrated history evidence")
        log_prob=weights-logsumexp(weights)
        for row,p in zip(ledger,log_prob,strict=True):
            row["conditional_log_probability"]=float(p)
        winner=int(weights.argmax())
        tensor={}
        mixed_tensor={}
        count_probability=np.zeros(max(len(r["calls"]) for r in ledger)+1)
        for row,p in zip(ledger,np.exp(log_prob),strict=True):
            count_probability[len(row["calls"])]+=p
            for cell in {(c["i"],c["j"],c["code"]) for c in row["calls"]}:
                label=",".join(map(str,cell))
                tensor[label]=tensor.get(label,0.)+float(p)
            for gen,pmu in {(c["i"],c["pmu"]) for c in row["calls"] if c["code"]==6}:
                label=f"{gen},{pmu}"
                mixed_tensor[label]=mixed_tensor.get(label,0.)+float(p)
        return dict(calls=ledger[winner]["calls"],winner=winner,histories=ledger,
            tensor=tensor,mixed_tensor=mixed_tensor,count_probability=count_probability.tolist(),
            first_report=first,source_count=len(indices),
            affine_histories=len(affine),switching_histories=len(ledger),rejected_histories=rejected,
            onset_asset_candidates=len(y)*len(indices),observed_gaps=gaps,
            scope="Conditional on screened histories of at most two nonoverlapping pulses plus observed gaps; fault location is conditional calibrated projection")
