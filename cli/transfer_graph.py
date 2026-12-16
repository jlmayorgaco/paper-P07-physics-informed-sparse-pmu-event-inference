"""Independent topology + path-admittance graph control. Not the published PI-MSA."""
import sys
from scipy.sparse.csgraph import shortest_path
from cli.paired_controls import (ROOT, development, windows, CLOCK, base, sw, torch,
                                 np, nn, threadpool_limits)
OUT = ROOT/"reproducibility/transfer_36"
EDGES = base.read(ROOT/"reproducibility/iekf/grid.json")["Line"]
ASSETS = [(i,i) for i in range(1,40)] + [tuple(sorted((e["bus1"],e["bus2"]))) for e in EDGES]


def operators():
    cost = np.zeros((39,39))
    for e in EDGES:
        i,j = e["bus1"]-1,e["bus2"]-1
        cost[i,j] = cost[j,i] = abs(complex(e["r"],e["x"]))*e["tap"]
    hops = shortest_path(cost, directed=False, unweighted=True)
    path = shortest_path(cost, directed=False)
    # Four parallel maps from observed terminals to all nodes and line midpoints.
    maps = []
    for kernel in [(hops <= 1), np.exp(-hops/2), 1/(path+.01), 1/(path+.01)**2]:
        nodes = kernel[:,np.array(sw.PMUS)-1].astype(float)
        lines = np.array([.5*(nodes[i-1]+nodes[j-1]) for i,j in ASSETS[39:]])
        w = np.vstack([nodes,lines])
        maps.append(w/np.maximum(w.sum(1,keepdims=True),1.e-8))
    return torch.tensor(np.stack(maps,1),dtype=torch.float32)


class Joint(nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer('maps',operators())
        self.register_buffer('edge',torch.arange(len(ASSETS))>=39)
        self.encoder = nn.Sequential(nn.Linear(270,64),nn.GELU(),nn.Linear(64,24))
        self.gate = nn.Linear(24,4)
        self.shared = nn.Sequential(nn.Linear(8*24,96),nn.GELU(),nn.Dropout(.1))
        self.family = nn.Linear(96,8)
        self.local = nn.Sequential(nn.Linear(49,32),nn.GELU(),nn.Linear(32,7))

    def forward(self,x):
        h = self.encoder(x.transpose(1,2).reshape(-1,8,270))
        summary = self.shared(h.flatten(1))
        gates = self.gate(h.mean(1)).softmax(1)
        w = torch.einsum("bm,smk->bsk",gates,self.maps)
        v = w@h
        q = torch.cat([v, v*h.amax(1,keepdim=True),self.edge[None,:,None].expand(len(x),-1,1)],2)
        joint = self.local(q)
        # Only branch-opening logits use the 46 branch rows.
        illegal = self.edge[:,None] != (torch.arange(7)[None,:]==1)
        return self.family(summary), joint.masked_fill(illegal,-1.e4)


def train():
    OUT.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(331)
    rng = np.random.default_rng(161206)
    samples,labels = [],[]
    for a,truth in development(False):
        x = windows(a)
        label = np.zeros((len(x),2),dtype=int)
        for e in truth:
            c = e["code"]
            i = int(e["source"][3:]) if c!=2 else 0
            ij = tuple(sorted((e["a"],e["b"]))) if c==2 else (i,i)
            if 36 in ij:
                raise ValueError("excluded source")
            label[abs(CLOCK-e["onset"])<=5] = c,ASSETS.index(ij)
        neg = np.flatnonzero(label[:,0]==0)
        hard = neg[np.argsort(abs(x[neg,5:9,:,4:]).max(axis=(1,2,3)))[-6:]]
        idx = np.unique(np.r_[hard,rng.choice(neg,18,replace=False),np.flatnonzero(label[:,0])])
        samples.append(x[idx])
        labels.append(label[idx])
    X,Y = torch.from_numpy(np.concatenate(samples)), torch.tensor(np.concatenate(labels),dtype=torch.long)
    pos,neg = torch.where(Y[:,0]!=0)[0], torch.where(Y[:,0]==0)[0]
    net = Joint()
    opt = torch.optim.AdamW(net.parameters(),lr=.002)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt,26)
    print(len(X),len(pos),flush=True)
    for epoch in range(26):
        idx = torch.cat([pos,pos,neg[torch.randperm(len(neg))[:5*len(pos)]]])
        for ids in idx[torch.randperm(len(idx))].split(192):
            cls,local = net(X[ids]*(.92+.16*torch.rand(len(ids),1,1,1)))
            c,k = Y[ids].T
            t = torch.where(c!=0)[0]
            loss = nn.functional.cross_entropy(cls,c)
            if len(t):
                loss = loss+.35*nn.functional.cross_entropy(local[t,:,c[t]-1],k[t])
            opt.zero_grad()
            loss.backward()
            opt.step()
        scheduler.step()
    np.savez(OUT/"joint.npz", **{k:v.detach().numpy() for k,v in net.state_dict().items()})


def network():
    net = Joint()
    with np.load(OUT/"joint.npz",allow_pickle=False) as z:
        net.load_state_dict({k:torch.from_numpy(z[k]) for k in z.files})
    return net.eval()


@torch.no_grad()
def scores(net,a):
    cls,local = net(torch.from_numpy(windows(a)))
    return cls.softmax(1).numpy(),local.argmax(1).numpy()


def locate(calls,local):
    out = []
    for call in calls:
        c = call["code"]
        if c==5:
            out.append(call)
            continue
        t = abs(CLOCK-call["onset"]).argmin()
        i,j = ASSETS[local[t,c-1]]
        out.append(dict(call,i=i,j=j,pmu=i if c==7 else call["pmu"]))
    return out


if __name__=="__main__":
    if (OUT/"protocol.json").exists() or sys.argv[1:]!=["train"]:
        raise ValueError("Train once before freeze")
    with threadpool_limits(limits=1,user_api="blas"):
        train()
