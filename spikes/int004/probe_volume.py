"""INT-004 spike: what the app's own ENC-01 probe answers on this machine.

Runs `OsVolumeProbe` (INT-007) on the app data folder and the home folder, or on folders given
with --folder, and prints the answer for each. Paths are not printed, only their labels.

    uv run python spikes/int004/probe_volume.py --out volume.json
"""

import argparse
import json
import os
import platform
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dataloaderpp.core.workspace import VolumeProbe
from dataloaderpp.infrastructure.locations import data_dir
from dataloaderpp.infrastructure.volume import OsVolumeProbe


def report(folders: Mapping[str, Path], *, probe: VolumeProbe) -> dict[str, Any]:
    return {
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "folders": {label: probe.check(folder).value for label, folder in folders.items()},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--folder", type=Path, action="append", default=[])
    args = parser.parse_args(argv)
    if args.folder:
        folders = {f"folder-{n}": path for n, path in enumerate(args.folder, start=1)}
    else:
        folders = {"data": data_dir(os.environ), "home": Path.home()}
    result = report(folders, probe=OsVolumeProbe())
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
