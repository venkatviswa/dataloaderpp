"""Regenerate the published JSON Schemas: ``uv run python -m dataloaderpp.schemas``."""

import sys
from pathlib import Path

from dataloaderpp.schemas import write_all

for path in write_all(Path(__file__).parent):
    sys.stdout.write(f"{path.name}\n")
