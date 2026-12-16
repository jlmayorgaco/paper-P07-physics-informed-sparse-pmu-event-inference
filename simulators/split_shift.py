"""Separate fresh ANDES draw. Use the parent joint perturbations unchanged."""
import sys
from simulators import plant_shift as panel

OUT = panel.ROOT/"reproducibility/split_shift"
WORK = panel.ROOT/"output/split_shift"
BLOCKS = 36

if __name__ in ("__main__","__mp_main__"):
    panel.OUT,panel.WORK = OUT,WORK
    panel.LOCK,panel.DRAW = OUT/"protocol.json",OUT/"draw.json"
    panel.SIZES = {"joint":BLOCKS}
    if __name__=="__main__":
        panel.draw(int(sys.argv[1]))
