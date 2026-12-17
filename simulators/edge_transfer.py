"""Same 360-run generator, new line and independent study directory."""
import sys
from simulators import edge_shift as study

HELD = "LINE1-2"
OUT = study.OUT.parent/"edge_transfer"
WORK = study.WORK.parent/"edge_transfer"
LOCK,DRAW,SEAL = (OUT/name for name in ("protocol.json","draw.json","seal.json"))

if __name__ in ("__main__","__mp_main__"):
    study.HELD = HELD
    study.OUT,study.WORK,study.LOCK,study.DRAW,study.SEAL = OUT,WORK,LOCK,DRAW,SEAL
    study.p.OUT,study.p.WORK,study.p.LOCK,study.p.DRAW = OUT,WORK,LOCK,DRAW
    study.p.SIZES = {"joint":study.PAIRS}
    if __name__=="__main__":
        study.draw(int(sys.argv[1]))
