"""Pinned stand worker entry. Importing this file starts no work."""

import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    paths = [str(root / "src"), str(root)]
    # An editable install may already expose src; duplicates change the package inventory.
    sys.path[:] = paths + [entry for entry in sys.path if entry not in paths]
    from product_search.infrastructure.stand_composition import worker_main

    worker_main(sys.argv[1], sys.argv[2])


if __name__ == "__main__":
    main()
