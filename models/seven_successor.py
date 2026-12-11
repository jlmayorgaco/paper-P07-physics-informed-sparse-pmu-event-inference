"""Frozen successor: torque-consistent covariance and complete onset proposals.

The V1 implementation remains immutable for prospective paired comparison.
"""
import numpy as np
from scipy.special import log_ndtr, logsumexp

from models.forensic_sweep import GaussianSweep, inputs
from models.iekf_grid import DT, DURATION
from models.iekf_reader import diff, episodes, SEPARATION
from models.seven_integrated import SevenIntegrated, amplitude_evidence
from models.seven_recovery import RecoveryReader


class TorqueConsistentReader(RecoveryReader):
    """Inject the same independent system-base torque uncertainty per machine."""
    def __init__(self, grid):
        super().__init__(grid)
        physical = grid.physical
        sigma = 3e-6 * float(np.median(grid.mass)) / DT
        injection = np.zeros((40, grid.g))
        injection[10:20] = np.diag(1 / grid.mass)
        _, jacobian = physical.flow(physical.x0, self.normal)
        response = DT * (np.eye(40) + .5 * DT * jacobian) @ injection * sigma
        self.q[10:20, 10:20] = 0.
        self.q[:40, :40] += response @ response.T
        self.torque_sd = sigma
        self.torque_response = response


def eligible_onsets(length, code):
    """Respect the actual prefix and complete active/recovery feature windows."""
    time = np.arange(length)
    before = 48 if code in (2, 3, 4) else 12
    after = max(54, DURATION[code] + 60) if code in (1, 2, 3, 4) else 54
    return (time >= before) & (time + after <= length)


def complete_leaders(tables, groups, excluded=None, per_family=3):
    proposals = []
    for code in (1, 2, 3, 4, 7):
        family = []
        for table, group in zip(tables, groups, strict=True):
            columns = [i for i, key in enumerate(group.keys) if key[0] == code]
            if not columns:
                continue
            valid = eligible_onsets(len(table), code)
            if excluded is not None:
                valid &= abs(np.arange(len(table)) - excluded[0]) >= SEPARATION
            values = np.where(valid, table[:, columns].max(axis=1), -np.inf)
            for _ in range(per_family):
                onset = int(values.argmax())
                if not np.isfinite(values[onset]):
                    break
                column = min(columns, key=lambda col: (-table[onset, col], group.keys[col]))
                family.append((float(values[onset]), onset, group.keys[column]))
                values[max(0, onset - 8):onset + 9] = -np.inf
        proposals.extend(sorted(family, key=lambda r: (-r[0], r[1], r[2]))[:per_family])
    return proposals


def mechanical_leaders(tables, groups, excluded=None, per_asset=2):
    """A strong generator cannot consume all proposals of a weaker generator."""
    proposals = []
    for table, group in zip(tables, groups, strict=True):
        for col, key in enumerate(group.keys):
            if key[0] != 3:
                continue
            valid = eligible_onsets(len(table), 3)
            if excluded is not None:
                valid &= abs(np.arange(len(table)) - excluded[0]) >= SEPARATION
            values = np.where(valid, table[:, col], -np.inf)
            for _ in range(per_asset):
                onset = int(values.argmax())
                if not np.isfinite(values[onset]):
                    break
                proposals.append((float(values[onset]), onset, key))
                values[max(0, onset - 53):onset + 54] = -np.inf
    return proposals


class SevenSuccessor(SevenIntegrated):
    def localize_event(self, reports, call):
        if call['code'] not in (3, 6):
            return super().localize_event(reports, call)
        proposal = super().localize_event(reports, call)
        # Source-calibration disagreement is diagnostic evidence. It must not
        # overwrite a source already compared by the switching physical model.
        return call | dict(location_status='switching dynamic source',
            calibrated_source=[proposal['i'], proposal['j']],
            location_ranked_assets=proposal.get('location_ranked_assets', []),
            location_costs=proposal.get('location_costs', []))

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
        seeds={(t,key) for _,t,key in complete_leaders(tables,self.groups,per_family=3)}
        seeds.update((t,key) for _,t,key in mechanical_leaders(tables,self.groups))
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
                if 0<=onset<len(y) and eligible_onsets(len(y),3)[onset]:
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
            proposals=complete_leaders(conditional,self.groups,excluded=event,per_family=1)
            proposals+=mechanical_leaders(conditional,self.groups,excluded=event,per_asset=1)
            for _,time,key in proposals:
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
                # Retain a distinct best timing/history for every generator,
                # rather than swapping sources only at one dominant time.
                for key in indices:
                    if key[0]!=3:
                        continue
                    compatible=[r for r in ranked if any(tuple(c["key"])==key for c in r["history"])]
                    if compatible:
                        row=compatible[0]
                        history=tuple((c["onset"]-first,tuple(c["key"])) for c in row["history"])
                        selected[history]=row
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
