"""Check the local release inputs before benchmarks and the installation rehearsal."""

import argparse
from pathlib import Path

from backend.isolation import verify
from scripts.package_preview import ROOT, collect
from scripts.rollback_smoke import PREVIOUS, verified


def preflight(previous: Path) -> None:
    verified(previous, PREVIOUS)
    if not verify():
        raise RuntimeError("Worker isolation checks failed")
    files = collect(ROOT)
    print(
        f"Validated {len(files)} package entries, worker isolation and rollback baseline."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    preflight(parser.parse_args().previous)
