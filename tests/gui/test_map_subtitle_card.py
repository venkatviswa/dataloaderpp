"""INT-114: Map's no-org line and its Connect card open with the same words.

Kept with the GUI tests because the card lives in mapping_page, which imports Qt.
"""

from __future__ import annotations

from dataloaderpp.ui.mapping_page import CONNECT_TITLE
from dataloaderpp.ui.mapping_view import NO_ENVIRONMENT


def test_the_line_and_the_card_open_alike() -> None:
    assert CONNECT_TITLE.startswith("Connect an org")
    assert NO_ENVIRONMENT.startswith("Connect an org")
