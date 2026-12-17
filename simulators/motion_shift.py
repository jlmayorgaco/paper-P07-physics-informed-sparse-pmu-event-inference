"""Independent replication of the 36-block design and paired generator-39 tests."""
import sys
from simulators import trajectory_shift as gen

OUT = gen.p.ROOT/"reproducibility/joint_motion"
WORK = gen.p.ROOT/"output/joint_motion"
BLOCKS = gen.BLOCKS
LOCK,DRAW,SEAL = (OUT/f for f in ("protocol.json","draw.json","seal.json"))

if __name__ in ("__main__","__mp_main__"):
    gen.OUT,gen.WORK,gen.LOCK,gen.DRAW,gen.SEAL = OUT,WORK,LOCK,DRAW,SEAL
    gen.p.OUT,gen.p.WORK,gen.p.LOCK,gen.p.DRAW = OUT,WORK,LOCK,DRAW
    gen.p.SIZES = {"joint":BLOCKS}
    if __name__=="__main__":
        gen.draw(int(sys.argv[1]))
