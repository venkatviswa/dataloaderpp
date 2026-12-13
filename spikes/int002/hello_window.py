"""INT-002 spike: the smallest PySide6 Widgets window, bundled as the windowed DataLoaderPP.

With --smoke --marker PATH it writes one line to PATH and quits as soon as the event loop
runs, so CI can prove the bundled window starts without a person watching.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--marker", type=Path)
    args = parser.parse_args(argv)

    from PySide6 import QtCore, QtWidgets

    app = QtWidgets.QApplication(sys.argv[:1])
    label = QtWidgets.QLabel("DataLoader++ packaging spike (INT-002)")
    label.resize(420, 120)
    label.show()

    def _smoke_exit() -> None:
        if args.marker is not None:
            args.marker.write_text(
                f"hello-window ok Qt {QtCore.qVersion()} platform {app.platformName()}\n",
                encoding="utf-8",
            )
        app.quit()

    if args.smoke:
        QtCore.QTimer.singleShot(0, _smoke_exit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
