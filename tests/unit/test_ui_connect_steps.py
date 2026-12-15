"""INT-061: the Connect dialog's steps and technical details, without Qt (ENV-06, CON-10,
CON-13, GUI-05). Synthetic values only."""

from dataloaderpp.ui.connect_view import (
    LeafState,
    Method,
    StepState,
    StepTrack,
    sign_in_steps,
    step_icon,
    technical_details,
)
from dataloaderpp.ui.environments import ConnectionState
from dataloaderpp.ui.skins import (
    SKINS,
    SkinId,
    contrast_ratio,
    minimum_ratio,
    panel_backgrounds,
    step_colors,
)

_KEY = "3MVG9SYNTHETICCONSUMERKEY000000"


def _texts(method: Method) -> list[str]:
    return [step.text for step in sign_in_steps(method)]


def test_each_method_has_its_own_steps() -> None:
    assert _texts(Method.BROWSER) == [
        "Open the sign-in page in your browser",
        "Sign in to Salesforce",
        "Confirm the org",
        "Verify the org and user",
    ]
    assert _texts(Method.SF_CLI) == [
        "Read the sf CLI sign-in",
        "Confirm the org",
        "Verify the org and user",
    ]


def test_a_new_track_waits_and_start_makes_the_first_step_active() -> None:
    track = StepTrack(Method.SF_CLI)
    assert track.states == (StepState.WAITING,) * 3
    track.start()
    assert track.states == (StepState.ACTIVE, StepState.WAITING, StepState.WAITING)


def test_the_browser_track_moves_as_the_sign_in_reports() -> None:
    track = StepTrack(Method.BROWSER)
    track.start()
    track.browser_opened()
    assert track.states == (
        StepState.DONE,
        StepState.ACTIVE,
        StepState.WAITING,
        StepState.WAITING,
    )
    track.org_reached()
    assert track.states == (StepState.DONE, StepState.DONE, StepState.ACTIVE, StepState.WAITING)
    track.confirmed()
    assert track.states == (StepState.DONE, StepState.DONE, StepState.DONE, StepState.ACTIVE)
    track.finish()
    assert track.states == (StepState.DONE,) * 4


def test_a_failure_stops_the_active_step_and_leaves_the_rest_waiting() -> None:
    track = StepTrack(Method.SF_CLI)
    track.start()
    track.stop()
    assert track.states == (StepState.STOPPED, StepState.WAITING, StepState.WAITING)


def test_the_track_never_moves_back_and_ignores_steps_its_method_lacks() -> None:
    track = StepTrack(Method.SF_CLI)
    track.start()
    track.org_reached()
    track.browser_opened()  # an sf CLI sign-in has no browser step
    assert track.states == (StepState.DONE, StepState.ACTIVE, StepState.WAITING)
    track.confirmed()
    track.org_reached()  # a late report never moves the track back
    assert track.states == (StepState.DONE, StepState.DONE, StepState.ACTIVE)


def test_an_already_bound_environment_verifies_without_the_confirm_step() -> None:
    track = StepTrack(Method.SF_CLI)
    track.start()
    track.finish()
    assert track.states == (StepState.DONE,) * 3
    track.reset()
    assert track.states == (StepState.WAITING,) * 3


def test_each_step_state_has_an_icon_from_the_bundled_set() -> None:
    assert step_icon(StepState.WAITING) == "circle-dashed"
    assert step_icon(StepState.ACTIVE) == "refresh-cw"
    assert step_icon(StepState.DONE) == "circle-check"
    assert step_icon(StepState.STOPPED) == "triangle-alert"


def test_browser_details_name_the_callback_and_scopes_and_never_the_key() -> None:
    leaf = LeafState(ConnectionState.UNAVAILABLE, message="The org blocks the app.")
    rows = technical_details(Method.BROWSER, leaf, "ConnectedAppBlockedError")
    assert rows == (
        ("Sign-in method", "Browser sign-in (recommended)"),
        ("Callback address", "http://127.0.0.1:1717/callback"),
        ("Scopes", "api, refresh_token"),
        ("Connection state", "✕ Unavailable"),
        ("Error", "ConnectedAppBlockedError"),
    )
    assert _KEY not in repr(rows)


def test_sf_cli_details_leave_out_the_browser_rows_and_a_missing_error() -> None:
    leaf = LeafState(ConnectionState.EXPIRED, api_version="62.0")
    rows = technical_details(Method.SF_CLI, leaf, None)
    assert rows == (
        ("Sign-in method", "Use my sf CLI sign-in"),
        ("Connection state", "⚠ Expired"),
        ("API version", "62.0"),
    )


def test_step_marks_stay_readable_on_the_panel_in_every_skin() -> None:
    for skin in SKINS.values():
        colors = step_colors(skin)
        assert set(colors) == {state.value for state in StepState}
        for color in colors.values():
            for background in panel_backgrounds(skin):
                assert contrast_ratio(color, background) >= minimum_ratio(skin), skin.id
    assert (
        step_colors(SKINS[SkinId.STANDARD])["done"]
        != step_colors(SKINS[SkinId.STANDARD])["stopped"]
    )
