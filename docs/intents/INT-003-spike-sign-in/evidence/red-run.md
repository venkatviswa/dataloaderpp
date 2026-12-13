# INT-003 red run

Dec 13, 2026, cloud workspace, before either spike script existed. All 18 new tests failed because the script was missing; INT-002's probe tests still passed after the loader change.

```text
      1 18 failed, 5 passed in 0.12s
      8 E   Failed: spike script pkce_loopback.py is missing
     10 E   Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_pkce.py::test_authorize_url_carries_challenge_state_and_loopback - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_callback_error_is_reported - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_callback_with_right_state_returns_code - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_callback_with_wrong_state_is_refused - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_s256_challenge_matches_rfc7636_vector - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_token_request_body_has_verifier_and_no_secret - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_token_summary_lists_keys_and_never_tokens - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_pkce.py::test_verifier_is_long_enough_and_url_safe - Failed: spike script pkce_loopback.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_cli_error_is_reported_by_name_and_message - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_display_summary_keeps_only_identity_fields - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_environment_drops_the_show_secrets_override - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_full_probe_with_fake_runner_never_holds_the_token - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_probe_reports_error_when_alias_unknown - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_token_summary_reports_shape_not_value - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_version_floor - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_version_parser[@salesforce/cli/2.136.8 darwin-arm64 node-v22.11.0-expected0] - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_version_parser[@salesforce/cli/2.140.1 win32-x64 node-v24.1.0\n-expected1] - Failed: spike script probe_sf_cli.py is missing
FAILED tests/unit/test_spike_sf_cli.py::test_version_parser[something else-None] - Failed: spike script probe_sf_cli.py is missing
```
