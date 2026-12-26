"""INT-086: how each step page leads on, and the note on a step opened early (GUI-01)."""

from __future__ import annotations

import pytest

from dataloaderpp.ui.home_view import STEPS, Progress, Step, StepState, progress
from dataloaderpp.ui.step_flow import (
    MASK_OPTIONAL,
    NEXT,
    TO_MASK,
    TO_MASK_NO_RECIPE,
    Gap,
    PageFacts,
    gap,
    lead,
    reopen,
)

IMPORTED = "csv_import/1"


def _progress(*done: Step) -> Progress:
    states = tuple(StepState.DONE if s in done else StepState.TODO for s in STEPS)
    return Progress(states=states)


def test_each_step_leads_to_the_next_and_load_is_last() -> None:
    assert [NEXT[s] for s in STEPS[:-1]] == list(STEPS[1:])
    assert Step.LOAD not in NEXT
    assert lead(Step.LOAD, _progress(*STEPS)) is None


@pytest.mark.parametrize("step", STEPS[:-1])
def test_continue_names_the_next_step(step: Step) -> None:
    strict = Progress(states=_progress().states, strict=True)
    found = lead(step, strict, PageFacts())
    assert found is not None
    assert found.label == f"Continue to {NEXT[step].value}"
    assert found.target is NEXT[step]


def test_without_strict_privacy_prepare_skips_mask_and_mask_is_optional() -> None:
    found = lead(Step.PREPARE, _progress(Step.IMPORT, Step.PREPARE))
    assert found is not None
    assert found.target is Step.MAP
    mask = lead(Step.MASK, _progress(Step.IMPORT))
    assert mask is not None
    assert mask.enabled
    assert mask.target is Step.MAP
    assert mask.reason == MASK_OPTIONAL


def test_with_strict_privacy_prepare_leads_to_mask_and_mask_needs_an_approval() -> None:
    prepared = Progress(states=_progress(Step.IMPORT, Step.PREPARE).states, strict=True)
    found = lead(Step.PREPARE, prepared)
    assert found is not None
    assert (found.target, found.enabled, found.reason) == (Step.MASK, True, TO_MASK)
    empty = lead(Step.PREPARE, prepared, PageFacts(recipe_steps=0))
    assert empty is not None
    assert (empty.target, empty.reason) == (Step.MASK, TO_MASK_NO_RECIPE)
    mask = lead(Step.MASK, prepared)
    assert mask is not None
    assert not mask.enabled
    assert mask.reason == "Approve a masked table in the privacy gate first."
    skipped = Progress(states=_progress(Step.IMPORT, Step.PREPARE, Step.MAP).states, strict=True)
    still = lead(Step.MASK, skipped)
    assert still is not None
    assert not still.enabled
    approved = Progress(states=_progress(Step.IMPORT, Step.PREPARE, Step.MASK).states, strict=True)
    done = lead(Step.MASK, approved)
    assert done is not None
    assert done.enabled
    assert reopen(approved, Step.VALIDATE).strict


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        (Step.IMPORT, "Import a table first."),
        (Step.PROFILE, "Run Profile now first."),
        (Step.PREPARE, "Replay all first, so Map gets the prepared rows."),
        (Step.MAP, "Save the mapping first."),
        (Step.VALIDATE, "Run checks first."),
    ],
)
def test_continue_is_off_with_one_line_until_the_step_is_done(step: Step, reason: str) -> None:
    found = lead(step, _progress())
    assert found is not None
    assert not found.enabled
    assert found.reason == reason


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        (Step.IMPORT, "Opens Profile for the imported table."),
        (Step.PROFILE, "Opens Prepare."),
        (Step.PREPARE, "Opens Map with the prepared table."),
        (Step.MAP, "Opens Validate with the saved mapping."),
    ],
)
def test_continue_is_on_once_the_step_is_done(step: Step, reason: str) -> None:
    found = lead(step, _progress(step))
    assert found is not None
    assert found.enabled
    assert found.reason == reason


def test_the_import_step_is_done_once_a_table_is_stored() -> None:
    found = lead(Step.IMPORT, progress([IMPORTED], mappings=0))
    assert found is not None
    assert found.enabled


def test_map_stays_off_while_the_mapping_has_unsaved_changes() -> None:
    found = lead(Step.MAP, _progress(Step.MAP), PageFacts(unsaved=True))
    assert found is not None
    assert not found.enabled
    assert found.reason == "Save the mapping first."


def test_map_says_how_many_columns_still_need_review() -> None:
    """INT-095: the note names the next move, not only the count."""
    found = lead(Step.MAP, _progress(), PageFacts(unsaved=True, to_review=2))
    assert found is not None
    assert found.reason == (
        "Review the 2 suggested columns first: press Keep all suggestions, "
        "or pick each and press Enter."
    )
    one = lead(Step.MAP, _progress(Step.MAP), PageFacts(to_review=1))
    assert one is not None
    assert not one.enabled
    assert (
        one.reason == "Review the suggested column first: pick it and press Keep this suggestion."
    )


def test_validate_leads_on_only_when_no_row_is_blocked() -> None:
    blocked = lead(Step.VALIDATE, _progress(Step.MAP), PageFacts(blocked=45))
    assert blocked is not None
    assert not blocked.enabled
    assert blocked.reason == "45 rows are blocked. Fix them in Prepare or exclude them first."
    one = lead(Step.VALIDATE, _progress(Step.MAP), PageFacts(blocked=1))
    assert one is not None
    assert one.reason.startswith("1 row is blocked.")
    clear = lead(Step.VALIDATE, _progress(Step.MAP), PageFacts(blocked=0))
    assert clear is not None
    assert clear.enabled
    assert clear.label == "Continue to Load"
    assert clear.reason == "Opens Load to plan the load."


@pytest.mark.parametrize("step", [Step.PROFILE, Step.PREPARE, Step.MAP])
def test_a_step_opened_before_any_import_names_it(step: Step) -> None:
    found = gap(step, _progress())
    assert found == Gap(needs=Step.IMPORT, text=f"{step.value} needs an imported table.")
    assert found.button == "Go to Import"
    assert gap(step, _progress(Step.IMPORT)) is None


def test_validate_opened_before_a_saved_mapping_names_map() -> None:
    found = gap(Step.VALIDATE, _progress(Step.IMPORT))
    assert found is not None
    assert found.text == "Validate needs a saved mapping."
    assert found.button == "Go to Map"
    assert gap(Step.VALIDATE, _progress(Step.IMPORT, Step.MAP)) is None


@pytest.mark.parametrize("step", [Step.IMPORT, Step.LOAD])
def test_import_and_load_have_no_note(step: Step) -> None:
    assert gap(step, _progress()) is None


def test_a_step_skipped_on_the_way_still_leads_on() -> None:
    skipped = progress([IMPORTED], mappings=1)
    found = lead(Step.PROFILE, skipped)
    assert found is not None
    assert found.enabled
    prepare = lead(Step.PREPARE, skipped)
    assert prepare is not None
    assert prepare.enabled


def test_prepare_with_no_steps_leads_on_with_the_imported_table() -> None:
    """INT-094: Prepare is optional, so with no steps Map gets the imported table."""
    found = lead(Step.PREPARE, _progress(Step.IMPORT), PageFacts(recipe_steps=0))
    assert found is not None
    assert found.enabled
    assert found.reason == "Opens Map with the imported table."


def test_prepare_with_steps_not_replayed_stays_off() -> None:
    """INT-094 keeps INT-086's message once there are steps to replay."""
    found = lead(Step.PREPARE, _progress(Step.IMPORT), PageFacts(recipe_steps=2))
    assert found is not None
    assert not found.enabled
    assert found.reason == "Replay all first, so Map gets the prepared rows."


# -- INT-097: checks made with an older mapping ---------------------------------------------


def test_out_of_date_checks_keep_load_off() -> None:
    from dataloaderpp.ui.step_flow import STALE_CHECKS

    found = lead(
        Step.VALIDATE,
        _progress(Step.IMPORT, Step.MAP, Step.VALIDATE),
        PageFacts(blocked=0, stale=True),
    )
    assert found is not None
    assert not found.enabled
    assert (
        found.reason
        == STALE_CHECKS
        == ("The mapping changed after these checks. Run the checks again.")
    )


def test_out_of_date_checks_show_validate_as_not_done() -> None:
    from dataloaderpp.ui.step_flow import reopen

    shown = reopen(_progress(Step.IMPORT, Step.MAP, Step.VALIDATE), Step.VALIDATE)
    assert shown.states[STEPS.index(Step.VALIDATE)] is StepState.CURRENT
    assert shown.states[STEPS.index(Step.MAP)] is StepState.DONE


def test_prepare_with_steps_since_the_last_replay_stays_off() -> None:
    """Review fix: a prepared table that doesn't match the steps on screen doesn't count,
    so Continue never opens the raw table as if it were prepared."""
    done = _progress(Step.IMPORT, Step.PREPARE)
    found = lead(Step.PREPARE, done, PageFacts(recipe_steps=2, prepared=False))
    assert found is not None
    assert not found.enabled
    assert found.reason == "Replay all first, so Map gets the prepared rows."
    replayed = lead(Step.PREPARE, done, PageFacts(recipe_steps=2, prepared=True))
    assert replayed is not None
    assert replayed.enabled
    no_steps = lead(Step.PREPARE, done, PageFacts(recipe_steps=0, prepared=False))
    assert no_steps is not None
    assert no_steps.enabled
