"""Screenshot comparison for GUI tests (GUI-06 tooling), with Qt's own QImage."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget

BASELINES = Path(__file__).resolve().parent.parent / "baselines"
UPDATE_ENV = "DLPP_UPDATE_BASELINES"
CHANNEL_TOLERANCE = 8
MAX_MISMATCH_RATIO = 0.002
FORMAT = QImage.Format.Format_ARGB32


@dataclass(frozen=True, slots=True)
class ImageDiff:
    size_matches: bool
    mismatched: int
    total: int

    @property
    def ratio(self) -> float:
        return self.mismatched / self.total if self.total else 0.0


def update_requested() -> bool:
    """True when the run may write baselines: asked for locally, never in CI."""
    return os.environ.get(UPDATE_ENV) == "1" and not os.environ.get("CI")


def render(widget: QWidget, width: int, height: int) -> QImage:
    """The widget drawn at a fixed size, in a fixed pixel format."""
    widget.resize(width, height)
    return widget.grab().toImage().convertToFormat(FORMAT)


def _pixels(image: QImage) -> bytes:
    # Keep the converted image alive while its bytes are copied: a PNG read from disk is
    # converted into a new image, and the buffer of a dropped temporary can be freed first.
    converted = image.convertToFormat(FORMAT)
    return bytes(converted.constBits())


def compare(
    actual: QImage,
    baseline: QImage,
    *,
    channel_tolerance: int = CHANNEL_TOLERANCE,
) -> ImageDiff:
    """Count pixels whose colour differs from the baseline by more than the tolerance in
    any channel."""
    total = actual.width() * actual.height()
    if actual.size() != baseline.size():
        return ImageDiff(size_matches=False, mismatched=total, total=total)
    ours, theirs = _pixels(actual), _pixels(baseline)
    if ours == theirs:
        return ImageDiff(size_matches=True, mismatched=0, total=total)
    mismatched = sum(
        1
        for start in range(0, len(ours), 4)
        if any(
            abs(a - b) > channel_tolerance
            for a, b in zip(ours[start : start + 4], theirs[start : start + 4], strict=True)
        )
    )
    return ImageDiff(size_matches=True, mismatched=mismatched, total=total)


def _diff_image(actual: QImage, baseline: QImage, channel_tolerance: int) -> QImage:
    diff = QImage(actual.size(), FORMAT)
    diff.fill(QColor("white"))
    for y in range(actual.height()):
        for x in range(actual.width()):
            a, b = actual.pixelColor(x, y), baseline.pixelColor(x, y)
            channels = zip(a.getRgb(), b.getRgb(), strict=True)
            if any(abs(i - j) > channel_tolerance for i, j in channels):
                diff.setPixelColor(x, y, QColor("magenta"))
    return diff


def assert_matches_baseline(
    actual: QImage,
    name: str,
    out_dir: Path,
    *,
    baselines: Path = BASELINES,
    channel_tolerance: int = CHANNEL_TOLERANCE,
    max_mismatch_ratio: float = MAX_MISMATCH_RATIO,
) -> None:
    """Fail unless ``actual`` matches ``baselines/<name>.png`` within the tolerance.

    A missing baseline fails, unless writing was asked for locally (``update_requested``),
    in which case it is written and the test skips so that the new file is reviewed in a
    pull request. A mismatch writes the actual image and a diff image to ``out_dir``.
    """
    path = baselines / f"{name}.png"
    if not path.is_file() or update_requested():
        if update_requested():
            path.parent.mkdir(parents=True, exist_ok=True)
            actual.save(str(path))
            pytest.skip(f"baseline {name} written; review it in a pull request")
        msg = (
            f"No baseline for {name}. Run the test locally on Linux with "
            f"QT_QPA_PLATFORM=offscreen and {UPDATE_ENV}=1 to write one, then review it "
            "in a pull request."
        )
        raise AssertionError(msg)
    baseline = QImage(str(path))
    diff = compare(actual, baseline, channel_tolerance=channel_tolerance)
    if diff.size_matches and diff.ratio <= max_mismatch_ratio:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    actual.save(str(out_dir / f"{name}.actual.png"))
    if not diff.size_matches:
        msg = (
            f"{name} has a different size from its baseline: {actual.width()}x"
            f"{actual.height()}, baseline {baseline.width()}x{baseline.height()}"
        )
        raise AssertionError(msg)
    _diff_image(actual, baseline, channel_tolerance).save(str(out_dir / f"{name}.diff.png"))
    msg = (
        f"{name} differs from its baseline: {diff.mismatched} of {diff.total} pixels "
        f"({diff.ratio:.2%}, at most {max_mismatch_ratio:.2%} allowed); images in {out_dir}"
    )
    raise AssertionError(msg)
