"""Copy the user guide pages and NOTICE into the app, so Help opens them offline (INT-084).

Run after changing docs/GETTING_STARTED.md, docs/FEATURES.md, docs/CLI_GUIDE.md,
docs/SECURITY_AND_PRIVACY.md or NOTICE. tests/gui/test_help_menu.py fails until the copies
match.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from dataloaderpp.ui.help_view import GUIDE_PAGES

ROOT = Path(__file__).resolve().parents[1]
HELP = ROOT / "src" / "dataloaderpp" / "ui" / "help"


def main() -> None:
    HELP.mkdir(exist_ok=True)
    for _title, name in GUIDE_PAGES:
        shutil.copyfile(ROOT / "docs" / name, HELP / name)
    shutil.copyfile(ROOT / "NOTICE", HELP / "NOTICE")
    print(f"copied {len(GUIDE_PAGES)} guide pages and NOTICE to {HELP.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
