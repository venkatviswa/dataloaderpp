# INT-048 red run

Tests written before the harness, Dec 13, 2026, at 97b043e plus the new tests, with every harness function stubbed to raise `NotImplementedError` so that the failures are about missing behaviour, not imports. Run: `QT_QPA_PLATFORM=offscreen uv run pytest tests/gui tests/unit/test_gui_test_rules.py`.

```
FAILED tests/gui/test_harness_accessibility.py::test_a_named_form_passes
FAILED tests/gui/test_harness_accessibility.py::test_an_unnamed_edit_and_an_icon_only_button_are_found
FAILED tests/gui/test_harness_accessibility.py::test_an_unnamed_widget_without_an_object_name_is_still_described
FAILED tests/gui/test_harness_accessibility.py::test_hidden_widgets_are_not_checked
FAILED tests/gui/test_harness_accessibility.py::test_parts_inside_a_combo_box_and_scroll_bars_are_ignored
FAILED tests/gui/test_harness_accessibility.py::test_tab_visits_the_form_in_order
FAILED tests/gui/test_harness_accessibility.py::test_a_button_without_keyboard_focus_is_unreachable
FAILED tests/gui/test_harness_accessibility.py::test_widgets_after_a_tab_trap_are_unreachable
FAILED tests/gui/test_harness_accessibility.py::test_disabled_widgets_need_not_be_reached
FAILED tests/gui/test_harness_screenshots.py::test_render_has_the_requested_size
FAILED tests/gui/test_harness_screenshots.py::test_the_same_image_matches
FAILED tests/gui/test_harness_screenshots.py::test_small_colour_jitter_is_within_tolerance
FAILED tests/gui/test_harness_screenshots.py::test_a_moved_shape_fails_and_writes_the_images
FAILED tests/gui/test_harness_screenshots.py::test_a_size_change_fails
FAILED tests/gui/test_harness_screenshots.py::test_a_size_change_against_a_baseline_says_so
FAILED tests/gui/test_harness_screenshots.py::test_a_missing_baseline_fails_with_how_to_write_one
FAILED tests/gui/test_harness_screenshots.py::test_update_mode_writes_the_baseline_and_skips
FAILED tests/gui/test_harness_screenshots.py::test_the_committed_swatch_baseline_matches
FAILED tests/gui/test_harness_screenshots.py::test_baselines_are_never_written_in_ci
FAILED tests/gui/test_harness_screenshots.py::test_painter_colours_are_exact
FAILED tests/gui/test_harness_transport.py::test_get_is_answered_from_the_routes
FAILED tests/gui/test_harness_transport.py::test_get_without_a_route_is_404
FAILED tests/gui/test_harness_transport.py::test_lower_case_get_is_a_get
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[POST]
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[PUT]
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[PATCH]
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[DELETE]
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[post]
FAILED tests/gui/test_harness_transport.py::test_any_other_method_is_refused_and_recorded[HEAD]
FAILED tests/gui/test_harness_transport.py::test_teardown_check_fails_on_a_refusal_the_code_swallowed
FAILED tests/gui/test_harness_transport.py::test_teardown_check_passes_after_reads_only
FAILED tests/unit/test_gui_test_rules.py::test_offscreen_is_set_only_in_the_linux_full_gate_job
E       AssertionError: assert [] == ['linux']
FAILED tests/unit/test_gui_test_rules.py::test_the_linux_full_gate_installs_the_gui_extra
E       AssertionError: assert 'uv sync --frozen --extra gui' in '- uses: actions/checkout@v7 ...
ERROR tests/gui/test_harness_services.py::test_data_folder_is_the_tests_own
ERROR tests/gui/test_harness_services.py::test_registry_starts_empty_and_writes_into_the_throwaway_folder
ERROR tests/gui/test_harness_services.py::test_preferences_load_defaults_from_the_throwaway_folder
ERROR tests/gui/test_harness_services.py::test_the_transport_is_the_fixtures
ERROR tests/gui/test_harness_transport.py::test_the_fixture_is_a_fresh_transport
33 failed, 11 passed, 9 errors in 0.96s
```

Every failure and error above but the two gate.yml cases ends in `E   NotImplementedError` from a harness stub (the errors are the fixtures, which call the stubs). The 11 that passed are the model tests (they exercise pytest-qt's own `qtmodeltester`, which this intent adds as a dependency rather than builds) and the static rules that already held with no GUI tests and no `ui` models.

A first run before this one had two wrong tests, fixed before the run above: the proxy filter test expected three rows for "C" when the default filter is case-sensitive (two match), and the broken-model test tried to inspect ignored log records, whereas pytest-qt fails any test on a model tester message by itself, so it now runs the broken model in an inner pytest run and expects that run to fail. After the harness code, one more test was corrected: the services test read `client_id` from a client, whose field is `id`.
