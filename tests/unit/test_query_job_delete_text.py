"""Board 44: what the Query tool and `dlpp query --bulk` say about a strict privacy
workspace's query job at Salesforce. Synthetic only."""

from dataloaderpp.cli.commands.query import _deleted_line
from dataloaderpp.ui.query_view import DELETE_FAILED_TAIL, _deleted_fact


def test_nothing_is_said_when_no_delete_was_asked() -> None:
    assert _deleted_fact(None) == ()
    assert _deleted_line(None) == []


def test_a_delete_is_said_and_a_failed_one_plainly() -> None:
    assert _deleted_fact(True) == (("At Salesforce", "Job deleted after the results were saved"),)
    assert _deleted_line(True) == ["job deleted at Salesforce after the results were saved"]
    assert _deleted_fact(False) == (("At Salesforce", "Delete failed; the job is still there"),)
    assert "still there" in _deleted_line(False)[0]
    assert "couldn't be deleted at Salesforce" in DELETE_FAILED_TAIL
