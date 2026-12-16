"""Generate a fresh combined mismatch draw in an isolated directory with the locked generator."""
import sys
from simulators import plant_shift as panel

OUT = panel.ROOT/"reproducibility/prefix_shift"
WORK = panel.ROOT/"output/prefix_shift"
BLOCKS = 24

if __name__ in ("__main__","__mp_main__"):
    # This applies inside spawned workers too. Leave the original panel untouched.
    panel.OUT,panel.WORK = OUT,WORK
    panel.LOCK,panel.DRAW = OUT/"protocol.json",OUT/"draw.json"
    panel.SIZES = {"joint":BLOCKS}
    if __name__=="__main__":
        panel.draw(int(sys.argv[1]))
