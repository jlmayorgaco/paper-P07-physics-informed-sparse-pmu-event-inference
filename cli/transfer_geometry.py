"""Conditional separation of normalized 35/36 responses at a common time and duration."""
import numpy as np
from scipy.linalg import cholesky, solve_triangular
from cli.transfer_trial import banks,model,pb,ref


def geometry():
    old,_,_,eq,obs = banks()
    rows = {}
    for dropped in (None,*pb.SITES[:7]):
        mask = np.tile(np.arange(7)!=(pb.SITES.index(dropped) if dropped else 7),len(pb.TAU))
        L = cholesky(old["cov"][np.ix_(mask,mask)],lower=True)
        responses = []
        for i in range(len(eq["load"])):
            bank = model.physical(old,obs,(min(i,3),float(i==4)))
            first = bank["signals"][5:7,mask]
            last = bank["off"][:,mask,5:7].transpose(0,2,1)
            both = np.stack([np.broadcast_to(first,last.shape),last],axis=2)
            whitened = solve_triangular(L,both.reshape(-1,len(L)).T,lower=True).T
            q = whitened.reshape(len(last),2,-1)
            responses.append(q)
        raw = np.array(responses)
        lengths = np.linalg.norm(raw,axis=-1)
        unit = raw/lengths[...,None]
        for fixed in (False,True):
            normal = unit[:,:,0]-unit[:,:,1]
            if fixed:
                normal = np.broadcast_to(normal[2],normal.shape)
            normal = normal/np.linalg.norm(normal,axis=-1,keepdims=True)
            signed = (normal[:,:,None,:]*unit).sum(-1)*[1.,-1.]
            if not fixed:
                np.testing.assert_allclose(signed[:,:,0],signed[:,:,1],atol=1.e-12)
            worst = signed.min(2)
            absolute = (signed*lengths).min(2)
            rows[("fixed" if fixed else "adapt")+(f"_{dropped}" if dropped else "")] = dict(
                absolute=absolute.tolist(),
                margin=worst.tolist(),range=[float(worst.min()),float(worst.max())],
                nonpositive=int((worst<=0).sum()))
    return dict(loads=eq["load"].tolist(),durations=model.D.tolist(),rows=rows)


if __name__=="__main__":
    with ref.threadpool_limits(limits=1):
        doc = geometry()
    for k,v in doc["rows"].items():
        print(k,np.round(np.percentile(v["absolute"],[0,50,100]),3))
