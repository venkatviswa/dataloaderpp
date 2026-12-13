"""Entry points for `dlpp` and `dataloaderpp`: stubs until INT-008 adds the CLI skeleton."""

import sys
from collections.abc import Sequence

NOT_BUILT = "DataLoader++ is not built yet: this is the 0.1.0 repository skeleton (INT-001)."


def main(argv: Sequence[str] | None = None) -> int:
    """Print the not-built message and return the exit code."""
    del argv  # INT-008 adds argument parsing and the exit-code table.
    print(NOT_BUILT)
    return 0


def run() -> None:
    """Console-script entry point."""
    raise SystemExit(main(sys.argv[1:]))
