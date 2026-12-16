"""Post-hoc noise sensitivity. Do not change the registered comparison."""
import io
import zipfile
import numpy as np
from threadpoolctl import threadpool_limits
from cli.boundary_trial import base, OUT, summarize, score_one
from cli.paired_read import load, read
from cli.score7030 import population
from cli.trial7030 import transfer, RAW, data


def run():
    bank, cuts = load()
    def infer(a):
        return read(a,bank,cuts,adapt_noise=True)
    predicted = {rid:infer(a) for rid,a in data("test")}
    test = [score_one(row["truth"],predicted[rid],row["block"]) for rid,row in population("test").items()]
    _,x,_ = transfer.read_competition(RAW)
    calls = transfer.stitch({k:infer(a) for k,a in transfer.chunks(x)},len(x))
    events,extra = base.score(population("raw")["raw"]["truth"], calls)
    raw = [dict(events=events,extra=extra,family="",block=0,failed=False)]
    with zipfile.ZipFile(OUT/"test.zip") as z:
        a = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
        import json
        labels = json.loads(z.read("design.json"))
    full = [score_one(row["truth"],infer(sample),row["block"]) for row,sample in zip(labels,a,strict=True)]
    result = dict(status="Exploratory after viewing transfer and registered results. No new data.",
                  calls=predicted, raw_calls=calls)
    for key,rows in [("test",test),("raw",raw),("nominal",full)]:
        m = summarize(rows)
        result[key] = {k:m[k] for k in ("scheduled","matched","correct_class","exact","extra",
                                        "quiet_with_alarm","f1_observed","by_class")}
        print(key,m["exact"],m["extra"],m["by_class"]["3"])
    path = OUT/"noise.json"
    if not path.exists():
        base.write(path,result)
    if base.read(path)!=result:
        raise ValueError("changed results")


if __name__=="__main__":
    with threadpool_limits(1):
        run()
