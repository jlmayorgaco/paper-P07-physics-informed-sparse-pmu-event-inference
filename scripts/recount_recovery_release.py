"""Rebuild a released recount without writing into its evidence directory."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import verify_recovery_return as verifier


def main():
    work = Path('output/recovery_return')
    evidence = Path('reproducibility/recovery_return')
    published = evidence/'independent_recount.json'
    paths = set(map(Path, json.loads((ROOT/work/'fit/freeze.json').read_bytes())['files']))
    paths.update((work/'fit/freeze.json', evidence/'panel_receipt.json', evidence/'comparison.json'))
    paths.update(p.relative_to(ROOT) for p in (ROOT/work/'replay').rglob('*.json'))
    # Re-run the original verifier against the archived files, writing its one
    # output to a fresh directory. JSON round-tripping normalizes integer keys.
    with TemporaryDirectory() as name:
        staging = Path(name)
        for rel in paths:
            if rel.is_absolute() or '..' in rel.parts:
                raise ValueError(f'Unsafe archived path: {rel}')
            destination = staging/rel
            destination.parent.mkdir(parents=True,exist_ok=True)
            try:
                os.link(ROOT/rel,destination)
            except OSError:
                shutil.copyfile(ROOT/rel,destination)
        original_root = verifier.ROOT
        try:
            verifier.ROOT = staging
            with contextlib.redirect_stdout(io.StringIO()):
                verifier.main()
        finally:
            verifier.ROOT = original_root
        actual = json.loads((staging/published).read_bytes())
        if actual != json.loads((ROOT/published).read_bytes()):
            raise ValueError('Published counts differ from the frozen per-report ledger')
        print(json.dumps({k:v['counts'] for k,v in actual['methods'].items()}))


if __name__=='__main__':
    main()
