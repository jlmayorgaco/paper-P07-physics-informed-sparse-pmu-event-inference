"""Train only on the three earlier archives' switch-only records."""
import numpy as np
import io
import json
import zipfile
from cli import trajectory_read as cli
from models import joint_motion as motion

OUT = cli.OUT.parent/"joint_motion"
INPUTS = [OUT.parent/n/"joint.zip" for n in ("plant_shift","prefix_shift","split_shift")]


def rows():
    for file,n in zip(INPUTS,[24,24,36],strict=True):
        seal = json.loads((file.parent/"seal.json").read_text())
        assert cli.parent.digest(file)==seal["arms"]["joint"]["archive"]
        with zipfile.ZipFile(file) as z:
            x = np.load(io.BytesIO(z.read("pmu.npy")),allow_pickle=False)
            labels = json.loads(z.read("labels.json"))["rows"]
        switch = sorted((r["block"],i) for i,r in enumerate(labels) if r["family"]=="switch")
        assert [b for b,i in switch]==list(range(n))
        for b,i in switch:
            e, = labels[i]["truth"]
            assert e["code"]==2
            yield x[i],e["end"]


if __name__=="__main__":
    with cli.parent.threadpool_limits(1):
        cov = motion.recovery(rows())
        OUT.mkdir(exist_ok=True)
        with (OUT/"recovery.npy").open("xb") as fp:
            np.save(fp,cov,allow_pickle=False)
