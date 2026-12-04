"""Causal fault/line proposal stream around the pinned electrical response bank.

This class proposes candidates only. Acceptance/rejection is explicit, and
profile scores are inexpensive screening quantities for a later normalized
native-state likelihood comparison.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np


def _load_runtime(path=None):
    if path is None:
        path = (Path(__file__).resolve().parents[1] / "output" / "reproducibility"
                / "runtime" / "src" / "bayes_v3" / "electrical.py")
    path = Path(path)
    spec = importlib.util.spec_from_file_location("_p07_native_electrical_proposals", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"could not load pinned electrical response module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NativeModeProposer:
    """Return up to one fault and one line proposal per causal 11-report window.

    `update(raw_prefix)` scans only windows ending within that prefix. It never
    changes active modes. Call `accept(proposal)` only after external
    adjudication; `reject(proposal)` leaves the active set and transition gate
    untouched so future windows remain eligible.
    """
    def __init__(self, *, bank_data=None, terminal_branches=None, runtime_path=None,
                 pretest_threshold=5., profile_gain_threshold=115.,
                 matched_fraction_threshold=0.,
                 minimum_transition_gap=None, native_end_proposals=False):
        self.runtime = _load_runtime(runtime_path)
        self.pre = int(self.runtime.PRE)
        self.post = int(self.runtime.POST)
        self.window = int(self.runtime.WINDOW)
        self.scale = np.asarray(self.runtime.SCALE, float)
        self.project = np.asarray(self.runtime.PROJECT, float)
        if bank_data is None:
            bank_data = self.runtime.bank()
        self.codes = np.asarray(bank_data[0], int)
        self.sites = np.asarray(bank_data[1]).astype(str)
        self.templates = np.asarray(bank_data[2], float)
        if (self.codes.ndim != 1 or self.sites.shape != self.codes.shape
                or self.templates.shape != (len(self.codes), self.window, 8, 4)):
            raise ValueError("electrical bank must be codes/sites and N x WINDOW x 8 x 4 templates")
        if len(self.codes) % 2:
            raise ValueError("response bank must contain both temporal alignments")
        self.bank_per_offset = len(self.codes)//2
        if not np.array_equal(self.codes[:self.bank_per_offset],
                              self.codes[self.bank_per_offset:]) or not np.array_equal(
                self.sites[:self.bank_per_offset], self.sites[self.bank_per_offset:]):
            raise ValueError("bank temporal alignment copies must preserve code/site ordering")
        self.terminals = (self.runtime.monitored_branches() if terminal_branches is None
                          else {str(k): np.asarray(v, int) for k,v in terminal_branches.items()})
        self.pretest_threshold=float(pretest_threshold)
        self.profile_gain_threshold=float(profile_gain_threshold)
        self.matched_fraction_threshold=float(matched_fraction_threshold)
        self.minimum_transition_gap=self.post if minimum_transition_gap is None else int(minimum_transition_gap)
        self.native_end_proposals=bool(native_end_proposals)
        self.cursor=self.window
        self.last_transition=-self.window
        self.active={}
        self.flat_cache={}

    def _catalog(self, mask):
        key=mask.tobytes()
        if key not in self.flat_cache:
            signatures=np.ascontiguousarray(self.templates[:,:,mask].reshape(len(self.codes),-1))
            self.flat_cache[key]=(signatures,np.einsum("ij,ij->i",signatures,signatures))
        return self.flat_cache[key]

    def _breaker(self, window):
        pre=window[:self.pre,:,2]; post=window[self.pre:,:,2]
        live=(window[:,:,4]>.5).all(axis=0)
        for site,branches in self.terminals.items():
            js=np.asarray(branches,int)
            js=js[live[js]]
            if not len(js):
                continue
            was_open=(2,str(site)) in self.active
            low,high=(pre,post) if was_open else (post,pre)
            if np.max(low[:,js])>3*self.scale[2] or np.min(high[:,js])<10*self.scale[2]:
                continue
            other=live.copy(); other[js]=False; other[-1]=False
            if not other.any():
                continue
            dv=window[-1,other,:2]-np.median(window[:self.pre,other,:2],axis=0)
            di=window[-1,other,3]-np.median(window[:self.pre,other,3],axis=0)
            di=(di+180)%360-180
            if np.max(np.abs(dv)/self.scale[:2])>4 or np.max(np.abs(di)/self.scale[3])>6:
                score=float((high[:,js].mean()/self.scale[2])**2)
                return str(site),score,was_open
        return None

    def _pretest(self, segment):
        left,right=segment[self.pre-2:self.pre],segment[self.pre:self.pre+2]
        present=(segment[self.pre-2:self.pre+2,:,4]>.5).all(axis=0)
        if present.sum()<3:
            return False
        d=(right[1,:,:4]-left[1,:,:4])-2*(left[1,:,:4]-left[0,:,:4])
        d[:,1]=(d[:,1]+np.pi)%(2*np.pi)-np.pi
        d[:,3]=(d[:,3]+180)%360-180
        d[-1,3]=0.
        return bool(np.max(np.abs(d[present]/self.scale))>=self.pretest_threshold)

    def _profile_family(self, code, window, mask, observed, signatures, norm, onset,
                        include_closings=True):
        family=(self.codes==int(code))
        indices=np.flatnonzero(family)
        if not len(indices):
            return None
        cross=np.einsum("ij,j->i",signatures,observed,optimize=False)
        candidates=[]
        lo,hi=.62,1.48
        # Births on already-active keys are not proposals for a duplicate input.
        for ix in indices:
            site=str(self.sites[ix]); key=(int(code),site)
            if key in self.active:
                continue
            offset=int(ix>=self.bank_per_offset)
            candidate_onset=int(onset)
            if candidate_onset-self.last_transition < self.minimum_transition_gap:
                continue
            amp=np.clip(cross[ix]/max(norm[ix],1e-20),lo,hi)
            score=float(2*amp*cross[ix]-amp*amp*norm[ix])
            candidates.append((score,int(ix),False,candidate_onset))

        # Removal hypotheses are allowed only for accepted matching inputs.
        for key,active in tuple(self.active.items()) if include_closings else ():
            if key[0]!=int(code):
                continue
            ixset=np.flatnonzero(family & (self.sites==key[1]))
            for ix in ixset:
                offset=int(ix>=self.bank_per_offset)
                candidate_onset=int(onset)
                if (candidate_onset < int(active["onset"])
                        or candidate_onset-self.last_transition < self.minimum_transition_gap):
                    continue
                amp=np.clip(-cross[ix]/max(norm[ix],1e-20),.20,3.)
                score=float(-2*amp*cross[ix]-amp*amp*norm[ix])
                candidates.append((score,int(ix),True,candidate_onset))
                if int(code)==2:
                    amps=np.maximum(15.,np.asarray(active["baseline_current"],float))
                    shape=self.templates[ix]*self.scale
                    quad=np.empty_like(shape)
                    quad[:,:,0],quad[:,:,1]=-shape[:,:,1],shape[:,:,0]
                    quad[:,:,2]=-amps*np.deg2rad(shape[:,:,3])
                    quad[:,:,3]=np.rad2deg(shape[:,:,2]/amps)
                    q=np.ascontiguousarray((quad/self.scale)[:,mask]).ravel()
                    h=signatures[ix]
                    gram=np.array([[norm[ix],h@q],[h@q,q@q]])
                    v=np.array([cross[ix],q@observed])
                    try:
                        coef=np.linalg.solve(gram+np.eye(2)*1.e-7,v)
                    except np.linalg.LinAlgError:
                        continue
                    score2=float(coef@v-2*np.log(len(observed)))
                    if coef[0]<0 and np.linalg.norm(coef)<=4:
                        candidates.append((score2,int(ix),True,candidate_onset))
        if not candidates:
            return None
        score,ix,closing,candidate_onset=max(candidates,key=lambda item:item[0])
        energy=max(float(observed@observed),1.)
        fraction=float(score/energy)
        # Retain the historical profile-gain floor as a coarse computation
        # screen. The explained fraction is reported for later adjudication,
        # but is not a cross-family gate: two simultaneous physical changes
        # can each explain less than 0.66 of their shared window energy.
        if score<self.profile_gain_threshold or fraction<self.matched_fraction_threshold:
            return None
        site=str(self.sites[ix])
        return dict(code=int(code),site=site,onset=int(candidate_onset),closing=bool(closing),
                    profile_gain=float(score),matched_fraction=fraction,
                    response_offset=int(ix>=self.bank_per_offset),proposal_kind="profile")

    def update(self, raw_prefix):
        """Propose per-family candidates from windows fully inside raw_prefix."""
        raw=np.asarray(raw_prefix)
        if raw.ndim!=3 or raw.shape[1:]!=(8,5):
            raise ValueError("raw_prefix must have shape (T,8,5)")
        if raw.shape[0]<self.window:
            return []
        proposals=[]
        for end in range(self.cursor,len(raw)+1):
            onset=end-self.post
            if onset-self.last_transition<self.minimum_transition_gap:
                continue
            segment=raw[end-self.window:end]
            if not self._pretest(segment):
                continue
            mask=np.repeat(np.all(segment[:,:,4]>.5,axis=0)[:,None],4,axis=1)
            mask[-1,3]=False
            if mask[:,0].sum()<3:
                continue
            if self.native_end_proposals:
                baseline_current=np.median(segment[:self.pre,:,2],axis=0)
                for (code,site),active in tuple(self.active.items()):
                    if onset < int(active["onset"]):
                        continue
                    proposals.append(dict(code=int(code),site=str(site),onset=int(onset),
                        closing=True,profile_gain=0.,matched_fraction=None,
                        proposal_kind="native_active_mode_end",proposed_at=end-1,
                        _baseline_current=baseline_current.copy()))
            y=self.runtime.coordinates(segment)
            residual=self.project@y[:,mask]
            observed=residual.ravel()
            energy=float(observed@observed)
            if energy<125.:
                continue
            signatures,norm=self._catalog(mask)
            for code in (1,2):
                candidate=self._profile_family(code,segment,mask,observed,signatures,norm,onset,
                                               include_closings=not self.native_end_proposals)
                if candidate is not None:
                    candidate["proposed_at"]=end-1
                    candidate["_baseline_current"]=np.median(segment[:self.pre,:,2],axis=0)
                    proposals.append(candidate)
            breaker=self._breaker(segment)
            if breaker is not None and not (self.native_end_proposals and breaker[2]):
                site,score,closing=breaker
                candidate_onset=int(onset)
                if candidate_onset-self.last_transition>=self.minimum_transition_gap:
                    candidate=dict(code=2,site=site,onset=candidate_onset,closing=bool(closing),
                                   profile_gain=float(score),matched_fraction=1.,
                                   response_offset=0,proposal_kind="monitored_branch_breaker",
                                   proposed_at=end-1,
                                   _baseline_current=np.median(segment[:self.pre,:,2],axis=0))
                    # Keep the trusted branch-current detector as the line
                    # proposal for this window, in the same way the runtime
                    # observer gives it precedence over the generic profile.
                    proposals=[p for p in proposals if not (p["proposed_at"]==end-1 and p["code"]==2
                        and not (self.native_end_proposals and p.get('closing', False)))]
                    proposals.append(candidate)
        self.cursor=max(self.cursor,len(raw)+1)
        return proposals

    def accept(self, proposal):
        """Commit one externally adjudicated proposal to the active ledger."""
        code=int(proposal["code"]); site=str(proposal["site"])
        if code not in (1,2):
            raise ValueError("only fault (1) and line (2) proposals are supported")
        onset=int(proposal["onset"])
        if onset-self.last_transition<self.minimum_transition_gap:
            raise ValueError("proposal violates accepted-transition spacing")
        key=(code,site)
        if proposal.get("closing",False):
            if key not in self.active:
                raise ValueError("cannot accept a close proposal for an inactive input")
            del self.active[key]
        else:
            if key in self.active:
                raise ValueError("cannot accept a duplicate birth for an active input")
            self.active[key]={"onset":onset,
                              "baseline_current":np.asarray(
                                  proposal.get("_baseline_current",np.zeros(8)),float).copy()}
        self.last_transition=onset

    @staticmethod
    def reject(proposal):
        """Rejecting a proposal intentionally has no persistent side effect."""
        return None
