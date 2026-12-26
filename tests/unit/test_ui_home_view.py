"""INT-057: what Home shows about a workspace, worked out without Qt (GUI-01).

A workspace's progress through the seven steps is read from what it already stores: its
artifacts' step versions and its saved mappings. Nothing new is recorded for it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from dataloaderpp.ui.home_view import (
    STEPS,
    Step,
    StepState,
    newest_table,
    progress,
    size_text,
    table_label,
    when_text,
)


def test_the_seven_steps_in_order() -> None:
    assert [step.value for step in STEPS] == [
        "Import",
        "Profile",
        "Prepare",
        "Mask",
        "Map",
        "Validate",
        "Load",
    ]


def test_an_empty_workspace_starts_at_import() -> None:
    found = progress([], mappings=0)
    assert found.states == (StepState.CURRENT,) + (StepState.TODO,) * 6
    assert found.current is Step.IMPORT
    assert found.done == 0
    assert found.word == "Empty"
    assert found.summary == "0 of 7 steps done"
    assert found.resume_page == "data"
    assert found.resume_label == "Start Import"


def test_an_import_and_a_profile_put_prepare_next() -> None:
    found = progress(["csv_import/1", None, "profile/1"], mappings=0)
    assert found.states[:3] == (StepState.DONE, StepState.DONE, StepState.CURRENT)
    assert found.current is Step.PREPARE
    assert found.word == "In progress"
    assert found.summary == "2 of 7 steps done"
    assert found.resume_page == "prepare"
    assert found.resume_label == "Resume Prepare"


@pytest.mark.parametrize("step", ["xlsx_import/1", "parquet_import/1"])
def test_every_import_kind_counts(step: str) -> None:
    assert progress([step], mappings=0).states[0] is StepState.DONE


@pytest.mark.parametrize("step", ["transform/trim/1", "recipe/1"])
def test_a_transform_or_a_recipe_run_counts_as_prepare(step: str) -> None:
    found = progress(["csv_import/1", step], mappings=0)
    assert found.states[2] is StepState.DONE
    # Profile was never run: it is skipped, not done, and Map comes next.
    assert found.states[1] is StepState.SKIPPED
    assert found.current is Step.MAP
    assert found.resume_page == "map"


def test_a_saved_mapping_counts_as_map() -> None:
    found = progress(["csv_import/1", "profile/1", "recipe/1"], mappings=1)
    assert found.states[4] is StepState.DONE
    # Without strict privacy, a Mask never run is skipped like any optional step.
    assert found.states[3] is StepState.SKIPPED
    assert found.current is Step.VALIDATE
    assert found.resume_label == "Resume Validate"


def test_validation_tables_mark_the_workspace_validated() -> None:
    found = progress(
        ["csv_import/1", "profile/1", "validated/clean/1", "validated/issues/1"], mappings=1
    )
    assert found.states == (
        StepState.DONE,
        StepState.DONE,
        StepState.SKIPPED,
        StepState.SKIPPED,
        StepState.DONE,
        StepState.DONE,
        StepState.CURRENT,
    )
    assert found.word == "Validated"
    assert found.resume_page == "jobs"
    assert found.resume_label == "Resume Load"


def test_a_job_result_completes_the_workspace() -> None:
    found = progress(["csv_import/1", "validated/clean/1", "job-result/1"], mappings=1)
    assert found.current is None
    assert found.states[-1] is StepState.DONE
    assert found.word == "Completed"
    assert found.resume_page == "jobs"
    assert found.resume_label == "Review loads"


def test_the_states_are_also_words() -> None:
    found = progress(["csv_import/1", "recipe/1"], mappings=0)
    assert found.description == (
        "Import done; Profile skipped; Prepare done; Mask to do; Map is next; Validate to do; "
        "Load to do"
    )


def test_without_strict_privacy_map_follows_prepare_and_mask_is_optional() -> None:
    found = progress(["csv_import/1", "recipe/1"], mappings=0)
    assert found.states[3] is StepState.TODO
    assert found.current is Step.MAP
    assert not found.strict


def test_with_strict_privacy_mask_follows_prepare() -> None:
    found = progress(["csv_import/1", "recipe/1"], mappings=0, strict=True)
    assert found.current is Step.MASK
    assert found.resume_page == "mask"
    assert found.strict


def test_a_masked_table_counts_as_mask_only_once_approved_when_strict() -> None:
    masked = ["csv_import/1", "recipe/1", "privacy-mask/1"]
    assert progress(masked, mappings=0).states[3] is StepState.DONE
    strict = progress(masked, mappings=0, strict=True)
    assert strict.states[3] is StepState.CURRENT
    approved = progress([*masked, "privacy-approval/1"], mappings=0, strict=True)
    assert approved.states[3] is StepState.DONE
    assert approved.current is Step.MAP


def test_a_masked_table_has_its_own_label() -> None:
    assert table_label("privacy-mask/1") == "Masked table"


def test_unknown_step_versions_are_ignored() -> None:
    assert progress(["something/else/1", None], mappings=0).word == "Empty"


NOW = datetime(2026, 12, 15, 15, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("moment", "text"),
    [
        (datetime(2026, 12, 15, 10, 24, tzinfo=UTC), "Today, 10:24 AM"),
        (datetime(2026, 12, 14, 15, 17, tzinfo=UTC), "Yesterday, 3:17 PM"),
        (datetime(2026, 1, 20, 14, 9, tzinfo=UTC), "Jan 20, 2:09 PM"),
        (datetime(2025, 1, 20, 14, 9, tzinfo=UTC), "Jan 20, 2025"),
        (datetime(2026, 12, 15, 0, 5, tzinfo=UTC), "Today, 12:05 AM"),
    ],
)
def test_friendly_times(moment: datetime, text: str) -> None:
    assert when_text(moment, NOW) == text


def test_times_are_read_in_the_clock_of_now() -> None:
    # 01:00 UTC on the 15th is still the 14th, 8 PM, five hours west.
    west = timezone(timedelta(hours=-5))
    moment = datetime(2026, 12, 15, 1, 0, tzinfo=UTC)
    assert when_text(moment, NOW.astimezone(west)) == "Yesterday, 8:00 PM"


def test_size_line() -> None:
    assert size_text("Imported table", 5000, 22) == "Imported table · 5,000 rows · 22 columns"
    assert size_text("Recipe output", 1, 1) == "Recipe output · 1 row · 1 column"
    assert size_text("Imported table", None, None) == "Imported table"


@pytest.mark.parametrize(
    ("step", "label"),
    [
        ("csv_import/1", "Imported table"),
        ("xlsx_import/1", "Imported table"),
        ("parquet_import/1", "Imported table"),
        ("transform/trim/1", "Transformed table"),
        ("recipe/1", "Recipe output"),
        ("retry/1", "Retry table"),
        ("validated/clean/1", "Validated clean rows"),
        ("validated/issues/1", "Validated issue rows"),
        ("profile/1", None),
        ("job-result/1", None),
        (None, None),
    ],
)
def test_table_labels(step: str | None, label: str | None) -> None:
    assert table_label(step) == label


class _Artifact:
    def __init__(self, ident: str, step: str | None, minute: int) -> None:
        self.id = ident
        self.step_version = step
        self.created_at = datetime(2026, 12, 15, 9, minute, tzinfo=UTC)
        self.row_count = 10


def test_newest_table_skips_profiles_and_results() -> None:
    artifacts = [
        _Artifact("a", "csv_import/1", 1),
        _Artifact("b", "recipe/1", 2),
        _Artifact("c", "profile/1", 3),
        _Artifact("d", "job-result/1", 4),
    ]
    found = newest_table(artifacts)
    assert found is not None
    assert found.id == "b"
    assert newest_table([_Artifact("c", "profile/1", 3)]) is None
