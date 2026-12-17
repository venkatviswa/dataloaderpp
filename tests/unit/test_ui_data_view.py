"""INT-014: the Data page presenter (EXP-02, EXP-03, EXP-05, EXP-06, GUI-01, GUI-05).

Every rule the grid and the profile panel show lives here, tested without Qt over the real
grid engine and a real profile of synthetic accounts.
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import polars as pl
import pytest

from dataloaderpp.application.preview import TablePreview, preview_table
from dataloaderpp.core.preview import (
    ColumnFilter,
    DrillKind,
    FilterOp,
    TableChoice,
    TableKind,
)
from dataloaderpp.core.profiling import DatasetProfile, Method, ProfileOptions
from dataloaderpp.engines.csv_import import LINEAGE_COLUMN
from dataloaderpp.engines.profiling import profile_table
from dataloaderpp.ui.data_view import REIMPORT_REASON, ColumnKind, DataPresenter

CREATED = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)
IDS = [f"001SYN00000{n:04d}AAA" for n in range(1, 13)]
IDS[11] = IDS[10]
ACCOUNTS = {
    LINEAGE_COLUMN: list(range(1, 13)),
    "Legacy_Id": IDS,
    "Name": [f"Synthetic Account {chr(65 + n % 6)}" for n in range(12)],
    "Phone": [f"(555) 201-{4400 + n % 5}" for n in range(10)] + ["555.201.7781", "555.201.7782"],
    "AnnualRevenue": ["1200", "900", "n/a", "100", "2.5", "40", "7", "8", "9", "10", "12", "12"],
    "Fax": [None] * 12,
    "Region": ["East"] * 12,
}


def _content() -> bytes:
    buffer = io.BytesIO()
    pl.DataFrame(ACCOUNTS, schema_overrides={"Fax": pl.String}).write_parquet(buffer)
    return buffer.getvalue()


def _profile(tmp_path: Path, content: bytes) -> DatasetProfile:
    path = tmp_path / "table.parquet"
    path.write_bytes(content)
    with duckdb.connect() as con:
        return profile_table(con, path, ProfileOptions())


class FakePreviews:
    def __init__(self, content: bytes, *, tables: bool = True) -> None:
        self.content = content
        self.profile: DatasetProfile | None = None
        self.has_tables = tables
        self.opened: list[tuple[str, str, str | None]] = []

    def tables(self, workspace_id: str, *, active_client: str | None) -> tuple[TableChoice, ...]:
        if not self.has_tables:
            return ()
        return (
            TableChoice(
                artifact_id="art_new", kind=TableKind.TRANSFORMED, rows=12, created_at=CREATED
            ),
            TableChoice(
                artifact_id="art_old", kind=TableKind.IMPORTED, rows=12, created_at=CREATED
            ),
        )

    def open(
        self, workspace_id: str, artifact_id: str, *, active_client: str | None
    ) -> TablePreview:
        self.opened.append((workspace_id, artifact_id, active_client))
        return preview_table(artifact_id, self.content, self.profile)


class FakeProfiles:
    def __init__(self, previews: FakePreviews, profile: DatasetProfile) -> None:
        self.previews = previews
        self.result = profile
        self.calls: list[tuple[str, str, ProfileOptions, str | None]] = []

    def profile(
        self,
        workspace_id: str,
        artifact_id: str,
        options: ProfileOptions,
        *,
        active_client: str | None,
    ) -> object:
        self.calls.append((workspace_id, artifact_id, options, active_client))
        self.previews.profile = self.result
        return self.result


class Clock:
    def __init__(self) -> None:
        self.ticks = [0.0, 0.4]

    def __call__(self) -> float:
        value = self.ticks[0]
        self.ticks = self.ticks[1:] or [value + 0.4]
        return value


@pytest.fixture
def content() -> bytes:
    return _content()


@pytest.fixture
def previews(content: bytes) -> FakePreviews:
    return FakePreviews(content)


@pytest.fixture
def profiles(tmp_path: Path, previews: FakePreviews, content: bytes) -> FakeProfiles:
    return FakeProfiles(previews, _profile(tmp_path, content))


@pytest.fixture
def data(previews: FakePreviews, profiles: FakeProfiles) -> DataPresenter:
    presenter = DataPresenter(previews, profiles, page_size=5)
    presenter.set_workspace("wsp_1", "cli_1")
    return presenter


@pytest.fixture
def profiled(data: DataPresenter) -> DataPresenter:
    data.profile_now()
    return data


def test_no_workspace_shows_a_note(previews: FakePreviews, profiles: FakeProfiles) -> None:
    presenter = DataPresenter(previews, profiles)
    assert presenter.table_labels() == []
    assert presenter.empty_text() == "Open a workspace to see its tables."
    assert presenter.page is None


def test_a_workspace_without_tables_says_so(content: bytes, profiles: FakeProfiles) -> None:
    presenter = DataPresenter(FakePreviews(content, tables=False), profiles)
    presenter.set_workspace("wsp_1", None)
    assert presenter.empty_text() == "This workspace has no tables yet. Import a file first."


def test_the_newest_table_opens_first(data: DataPresenter, previews: FakePreviews) -> None:
    when = CREATED.astimezone().strftime("%Y-%m-%d %H:%M")
    assert data.table_labels() == [
        f"Transformed table · 12 rows · {when}",
        f"Imported table · 12 rows · {when}",
    ]
    assert previews.opened == [("wsp_1", "art_new", "cli_1")]
    assert data.empty_text() == ""
    assert data.count_text() == "12 rows, no filter"
    assert data.columns_text() == "Columns (6 of 6)"
    assert data.sort_text() == "Sort: none"
    data.choose_table(1)
    assert previews.opened[-1][1] == "art_old"


def test_pages_move_through_the_rows(data: DataPresenter) -> None:
    assert data.range_text() == "Rows 1 to 5 of 12"
    assert (data.can_previous(), data.can_next()) == (False, True)
    data.next_page()
    assert data.range_text() == "Rows 6 to 10 of 12"
    data.next_page()
    assert data.range_text() == "Rows 11 to 12 of 12"
    assert data.can_next() is False
    data.previous_page()
    assert data.range_text() == "Rows 6 to 10 of 12"


def test_search_counts_matches_and_starts_at_the_top(data: DataPresenter) -> None:
    data.next_page()
    data.set_search("555.201")
    assert data.count_text() == "2 of 12 rows match"
    assert data.range_text() == "Rows 1 to 2 of 2"
    data.set_search("nothing like this")
    assert data.range_text() == "No rows match"


def test_header_clicks_sort_up_then_down(data: DataPresenter) -> None:
    data.sort_by("AnnualRevenue")
    assert data.sort_text() == "Sort: AnnualRevenue ↑"
    assert data.page is not None
    assert data.page.row_numbers[0] == 5
    data.sort_by("AnnualRevenue")
    assert data.sort_text() == "Sort: AnnualRevenue ↓"
    data.clear_sort()
    assert data.sort_text() == "Sort: none"


def test_filters_add_up_and_clear(data: DataPresenter) -> None:
    data.add_filter(ColumnFilter(column="Phone", op=FilterOp.CONTAINS, value="(555)"))
    assert data.count_text() == "10 of 12 rows match"
    assert data.filter_texts() == ["Phone contains (555)"]
    data.add_filter(ColumnFilter(column="AnnualRevenue", op=FilterOp.EQUALS, value="7"))
    assert data.count_text() == "1 of 12 rows match"
    data.clear_filters()
    assert data.filter_texts() == []
    assert data.count_text() == "12 rows, no filter"


def test_columns_can_be_hidden(data: DataPresenter) -> None:
    data.set_columns(("Name", "Phone"))
    assert data.columns_text() == "Columns (2 of 6)"
    assert data.page is not None
    assert data.page.columns == ("Name", "Phone")
    assert data.all_columns() == ("Legacy_Id", "Name", "Phone", "AnnualRevenue", "Fax", "Region")


def test_headers_show_the_inferred_type_once_profiled(data: DataPresenter) -> None:
    assert data.header("Legacy_Id") == "Legacy_Id"
    data.profile_now()
    assert data.header("Legacy_Id") == "Legacy_Id\ntext · ID?"
    assert data.header("AnnualRevenue") == "AnnualRevenue\nmixed"
    assert data.header("Fax") == "Fax\nempty"
    assert data.header("Phone") == "Phone\ntext"


def test_profile_now_profiles_the_open_table(data: DataPresenter, profiles: FakeProfiles) -> None:
    assert data.has_profile() is False
    assert data.profile_note() == (
        "Profile now counts filled, missing, unique and duplicate values in every column and "
        "finds their formats and issues."
    )
    data.profile_now()
    assert profiles.calls == [("wsp_1", "art_new", ProfileOptions(), "cli_1")]
    assert data.has_profile() is True
    assert data.profile_note() == ""


def test_the_selected_column_shows_its_profile(profiled: DataPresenter) -> None:
    profiled.select_column("Phone")
    assert profiled.column_title() == "Phone inferred: text"
    assert profiled.method_text() == "Exact"
    rows = dict(profiled.profile_rows())
    assert list(rows) == ["Rows", "Null or blank", "Unique", "Duplicates", "Length", "Formats"]
    assert rows["Rows"] == "12"
    assert rows["Null or blank"] == "0"
    assert rows["Length"] == "12 to 14"
    assert rows["Formats"] == "2"


def test_a_light_profile_says_so(profiles: FakeProfiles, data: DataPresenter) -> None:
    """INT-052: a light profile (wide tables) skips summaries, and the label says so."""
    profiles.result = profiles.result.model_copy(update={"depth": "light"})
    data.profile_now()
    assert data.method_text() == "Exact, light"
    profiles.result = profiles.result.model_copy(
        update={"method": Method(kind="sampled", sample_size=1000)}
    )
    data.profile_now()
    assert data.method_text() == "Sampled: 1,000 rows, light"


def test_formats_show_shapes_and_open_their_rows(profiled: DataPresenter) -> None:
    profiled.select_column("Phone")
    formats = profiled.formats()
    assert [f.text for f in formats] == [
        "(999) 999-9999 · 10 (83%)",
        "999.999.9999 · 2 (17%)",
        "Null or blank · 0 (0%)",
    ]
    second = formats[1].drill
    assert second is not None
    assert second.kind is DrillKind.SHAPE
    profiled.drill(second)
    assert profiled.drill_text() == "Showing 2 Phone rows shaped 999.999.9999"
    assert profiled.page is not None
    assert profiled.page.row_numbers == (11, 12)
    profiled.clear_drill()
    assert profiled.drill_text() == ""
    assert profiled.count_text() == "12 rows, no filter"


def test_issues_name_columns_and_count_the_rows_behind_them(profiled: DataPresenter) -> None:
    issues = {i.text: i for i in profiled.issues()}
    assert set(issues) == {
        "⚠ Mixed format Phone, 2 formats, 2 rows off the main one",
        "Candidate ID Legacy_Id, 2 rows repeat a value",
        "⚠ Mixed type AnnualRevenue, 1 row not decimal",
        "All null Fax, 12 rows",
        "Constant Region",
    }
    mixed = issues["⚠ Mixed type AnnualRevenue, 1 row not decimal"]
    assert mixed.drill is not None
    profiled.drill(mixed.drill)
    assert profiled.page is not None
    assert profiled.page.row_numbers == (3,)
    assert issues["Constant Region"].drill is None
    assert issues["Constant Region"].column == "Region"
    for issue in issues.values():
        assert "East" not in issue.text


def test_issues_wait_for_a_profile(data: DataPresenter) -> None:
    assert data.issues() == []
    assert data.formats() == []


def test_prepare_actions_name_the_table_and_column(data: DataPresenter) -> None:
    """INT-018: Open in Prepare, Add fix step and Exclude column work; re-import waits."""
    target = data.prepare_target()
    assert target is not None
    assert target[1] == data.selected_column
    assert "dlpp import" in REIMPORT_REASON
    assert "only advice" in data.advice_text()


def test_no_table_means_no_prepare_target(previews: FakePreviews, profiles: FakeProfiles) -> None:
    presenter = DataPresenter(previews, profiles)
    assert presenter.prepare_target() is None


def test_timing_is_shown(previews: FakePreviews, profiles: FakeProfiles) -> None:
    presenter = DataPresenter(previews, profiles, clock=Clock())
    presenter.set_workspace("wsp_1", None)
    assert presenter.timing_text() == "Counts exact · page in 0.4 s"


def test_changing_workspace_starts_again(data: DataPresenter) -> None:
    data.set_search("Synthetic")
    data.set_workspace(None, None)
    assert data.page is None
    assert data.table_labels() == []
    assert data.count_text() == ""


# INT-056: what the redesigned Data Explorer shows, still without Qt.


def test_the_title_names_the_table_and_its_size(data: DataPresenter) -> None:
    when = CREATED.astimezone().strftime("%Y-%m-%d %H:%M")
    assert data.title_text() == "Transformed table"
    assert data.meta_text() == f"12 rows · 6 columns · made {when}"


def test_no_table_means_no_title(previews: FakePreviews, profiles: FakeProfiles) -> None:
    presenter = DataPresenter(previews, profiles)
    assert (presenter.title_text(), presenter.meta_text()) == ("", "")


def test_column_meta_waits_for_a_profile(data: DataPresenter) -> None:
    assert data.column_meta("Phone") is None


def test_column_meta_gives_each_column_its_kind_and_quality(profiled: DataPresenter) -> None:
    kinds = {c: profiled.column_meta(c).kind for c in profiled.all_columns()}  # type: ignore[union-attr]
    assert kinds == {
        "Legacy_Id": ColumnKind.ID,
        "Name": ColumnKind.TEXT,
        "Phone": ColumnKind.TEXT,
        "AnnualRevenue": ColumnKind.MIXED,
        "Fax": ColumnKind.EMPTY,
        "Region": ColumnKind.TEXT,
    }
    phone = profiled.column_meta("Phone")
    assert phone is not None
    # Two of twelve phone numbers are off the main shape: the bar shows them apart.
    assert phone.filled == pytest.approx(10 / 12)
    assert phone.flagged == pytest.approx(2 / 12)
    assert phone.tooltip == (
        "Phone: Text, 100% filled, 0% missing, 17% off the main format or type"
    )
    assert phone.icon == "type"
    fax = profiled.column_meta("Fax")
    assert fax is not None
    assert (fax.filled, fax.flagged, fax.icon) == (0.0, 0.0, "circle-dashed")
    assert profiled.column_meta("AnnualRevenue").icon == "triangle-alert"  # type: ignore[union-attr]
    assert profiled.column_meta("Legacy_Id").icon == "key-round"  # type: ignore[union-attr]


def test_the_inspector_figures_add_up(profiled: DataPresenter) -> None:
    profiled.select_column("Phone")
    assert profiled.kind_text() == "Text · Exact"
    assert profiled.stat_rows() == [
        ("Total rows", "12"),
        ("Filled", "12"),
        ("Missing", "0"),
        ("Unique", "7"),
        ("Duplicates", "5"),
        ("Length", "12 to 14"),
        ("Formats", "2"),
    ]
    profiled.select_column("Fax")
    rows = dict(profiled.stat_rows())
    assert (rows["Filled"], rows["Missing"]) == ("0", "12")


def test_format_bars_match_the_format_rows(profiled: DataPresenter) -> None:
    profiled.select_column("Phone")
    bars = profiled.format_bars()
    rows = profiled.formats()
    assert [b.label for b in bars] == ["(999) 999-9999", "999.999.9999", "Null or blank"]
    assert [b.percent for b in bars] == ["83%", "17%", "0%"]
    assert sum(b.share for b in bars) == pytest.approx(1.0)
    assert [b.drill for b in bars] == [r.drill for r in rows]


def test_format_bars_wait_for_a_profile(data: DataPresenter) -> None:
    data.select_column("Phone")
    assert data.format_bars() == []
    assert data.stat_rows() == []
    assert data.kind_text() == ""


def test_column_issues_keep_only_the_selected_column(profiled: DataPresenter) -> None:
    profiled.select_column("Phone")
    assert [i.text for i in profiled.column_issues()] == [
        "⚠ Mixed format Phone, 2 formats, 2 rows off the main one"
    ]
