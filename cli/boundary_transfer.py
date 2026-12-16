"""Post-hoc catalogue and format shifts. Keep the paired method and its calibration fixed."""
import io
import zipfile
from cli.boundary_trial import base, LOCK, OUT, pb, np, threadpool_limits, summarize, score_one
from cli.trial7030 import transfer, simultaneous, RAW, data, FREEZE, LABELS
from cli.score7030 import population
from cli.paired_read import read as adapted


def run():
    doc = base.read(LOCK)
    cuts = {int(c):v for c,v in doc["cuts"]["paired"].items()}
    with zipfile.ZipFile(OUT/"test.zip") as f:
        bank = dict(np.load(io.BytesIO(f.read("bank.npz")), allow_pickle=False))
    def read(a):
        s = pb.scores(a, bank)
        return pb.output(s, pb.propose(s), cuts)

    report = dict(lock=base.digest(LOCK), status="Historical post-hoc transport, no adaptation")
    pred = {rid:read(a) for rid,a in data("test")}
    meta = population("test")
    if set(meta) != set(pred):
        raise ValueError("coverage")
    scores = [score_one(row["truth"], pred[rid], row["block"]) for rid,row in meta.items()]
    assets = {tuple(k) for k in np.vstack([bank["step_keys"], bank["sites"]])}
    def within(e):
        c = 3 if e["code"] == 6 else e["code"]
        return c in (5,7) or (c,e["i"],e["j"]) in assets
    report["test"] = summarize(scores)
    for k in ["covered_assets","exact_covered","exact_other"]:
        report["test"].pop(k)  # score7030 eligibility belongs to the former catalogue.
    events = [e for r in scores for e in r["events"]]
    report["joint_eligible"] = sum(within(e) for e in events)
    report["exact_eligible"] = sum(e["exact"] for e in events if within(e))
    expected = base.read(FREEZE)["raw"]
    for path in [LABELS, *(RAW/f"Bus{b}_Competition_Data_nanmask.csv" for b in pb.SITES)]:
        if base.digest(path) != expected[path.name]:
            raise ValueError("historical data changed")
    _, x, _ = transfer.read_competition(RAW)
    chunks = {k:read(a) for k,a in transfer.chunks(x)}
    stitched = transfer.stitch(chunks, len(x))
    for name,calls in [("raw_native", stitched),("raw_historical", simultaneous(stitched,x))]:
        truth = population("raw")["raw"]["truth"]
        ev, extra = base.score(truth, calls)
        scored = dict(events=ev, extra=extra, family="", block=0, failed=False)
        stats = summarize([scored])
        report[name] = {k:stats[k] for k in ("scheduled","matched","correct_class","exact","extra",
                                                "precision","recall","f1_observed","by_class")}
        report[name]["calls"] = calls
    for k in ("test","raw_native","raw_historical"):
        m = report[k]
        print(k, [m[z] for z in ("scheduled","matched","correct_class","exact","extra")])
    print("eligible",report["joint_eligible"],report["exact_eligible"])
    filename = OUT/"transfer.json"
    if not filename.exists():
        base.write(filename, report)
    if report != base.read(filename):
        raise ValueError("inconsistent transfer check")
    # Separate post-hoc diagnostic. Preserve the raw result and publish the repair independently.
    mapped = {rid:adapted(a,bank,cuts) for rid,a in data("test")}
    changed = [score_one(row["truth"],mapped[rid],row["block"]) for rid,row in meta.items()]
    adjusted = summarize(changed)
    for k in ("covered_assets","exact_covered","exact_other"):
        adjusted.pop(k)
    chunks2 = {k:adapted(a,bank,cuts) for k,a in transfer.chunks(x)}
    raw2 = transfer.stitch(chunks2,len(x))
    assert raw2 == stitched
    with zipfile.ZipFile(OUT/"test.zip") as f:
        test = np.load(io.BytesIO(f.read("pmu.npy")),allow_pickle=False)
    previous = base.read(OUT/"predictions.json")
    for name in ("rows","without29"):
        if name == "without29":
            test[:,:,pb.SITES.index(29),:] = 0.
        for a,row in zip(test,previous[name],strict=True):
            assert adapted(a,bank,cuts)==row["paired"]
    saved = OUT/"prefix.json"
    receipt = dict(original=base.digest(filename), status="Post-hoc common-prefix adapter. "
                    "Fresh panel predictions on both views and RAW0001 unchanged.", test=adjusted,
                    predictions=mapped)
    if not saved.exists():
        base.write(saved,receipt)
    if base.read(saved)!=receipt:
        raise ValueError("inconsistent prefix results")
    print("after prefix fix", adjusted["exact"], adjusted["extra"], adjusted["by_class"])


if __name__ == "__main__":
    with threadpool_limits(1):
        run()
