"""Generate the labelled evaluation dataset into evaluation/dataset/."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for candidate in (ROOT.parent / "backend", ROOT.parent):
    if (candidate / "samplegen").is_dir():
        sys.path.insert(0, str(candidate))
        break

from samplegen.dataset import build_dataset  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "dataset")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    manifest = build_dataset(args.out, args.seed)
    print(f"Wrote {len(manifest['files'])} files to {args.out}")
