"""Two trainable window classifiers with the same labels, clock and loss."""
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from models.seven_windows import ASSETS, CLASSES


class Graph(nn.Module):
    def __init__(self, W):
        super().__init__()
        self.register_buffer("W", torch.tensor(W, dtype=torch.float32))
        self.local = nn.Sequential(nn.Linear(9, 24), nn.GELU())
        self.conv = nn.Linear(48, 16)
        self.time = nn.Sequential(nn.Conv1d(16, 16, 3, padding=1), nn.GELU(),
                                  nn.AvgPool1d(3), nn.Flatten(), nn.Linear(160, 24), nn.GELU())
        self.readout = nn.Sequential(nn.Linear(8*24, 96), nn.GELU(), nn.Dropout(.1),
                                     nn.Linear(96, len(ASSETS)))

    def forward(self, x):
        a = self.local(x)
        h = F.gelu(self.conv(torch.cat((a, self.W @ a), dim=-1)))
        z = self.time(h.permute(0,2,3,1).reshape(-1,16,30))
        return self.readout(z.reshape(len(x),-1))


class Temporal(nn.Module):
    def __init__(self):
        super().__init__()
        self.input = nn.Linear(72, 64)
        self.pos = nn.Parameter(.1*torch.randn(1,30,64))
        self.encoder = nn.TransformerEncoder(
            nn.TransformerEncoderLayer(64, 4, 128, .1, "gelu", batch_first=True), 2,
            enable_nested_tensor=False)
        self.readout = nn.Sequential(nn.Linear(64*5, 96), nn.GELU(), nn.Dropout(.1),
                                     nn.Linear(96, len(ASSETS)))

    def forward(self, x):
        h = self.encoder(self.input(x.flatten(2))+self.pos)
        return self.readout(h.reshape(len(x),5,6,64).mean(2).flatten(1))


def fit(arm, W, x, y, seed, validation):
    torch.manual_seed(seed)
    torch.set_num_threads(4)
    torch.use_deterministic_algorithms(True)
    net = Graph(W) if arm=="gnn" else Temporal()
    x, y = torch.from_numpy(x), torch.tensor(y,dtype=torch.long)
    cls = torch.tensor(CLASSES, dtype=torch.long)
    membership = F.one_hot(cls, 8).float()
    opt = torch.optim.AdamW(net.parameters(), lr=.002)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, 32)
    pos = torch.where(y!=0)[0]
    neg = torch.where(y==0)[0]
    # Include every positive each epoch. Mix hard near-event negatives and background.
    best = None
    for epoch in range(1,33):
        net.train()
        idx = torch.cat([pos, pos, neg[torch.randperm(len(neg))[:6*len(pos)]]])
        for batch in idx[torch.randperm(len(idx))].split(128):
            a = x[batch]
            z = net(a*(.92+.16*torch.rand(len(a),1,1,1)))
            target = y[batch]
            group = (z.softmax(1)@membership).clamp_min(1e-9)
            loss = F.cross_entropy(z, target) + F.nll_loss(group.log(), cls[target])
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 2.)
            opt.step()
        scheduler.step()
        if epoch%8 == 0:
            result = validation(net)
            if best is None or result["rank"] > best[0]["rank"]:
                best = result, epoch, {k:v.detach().clone() for k,v in net.state_dict().items()}
    result, epoch, weights = best
    net.load_state_dict(weights)
    return net, dict(result, epoch=epoch, parameters=sum(v.numel() for v in net.parameters()))


@torch.inference_mode()
def predict(net, x):
    torch.set_num_threads(4)
    net.eval()
    return np.concatenate([net(z).softmax(1).numpy() for z in torch.from_numpy(x).split(192)])
