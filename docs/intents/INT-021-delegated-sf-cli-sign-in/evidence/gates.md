# INT-021 gate run

Code in one commit: c2b2b1b. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 14, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,262 passed, 2 skipped, 5 deselected (118 new). mypy strict, ruff, import contracts (7 kept), core branch coverage, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-021 is listed in docs/delivery/ci-owed.md. `sf` is a separate install on each platform and the tests use a fake runner, so they pass anywhere; the Windows run matters for `sf.cmd` lookup through `shutil.which`.

No new libraries. HTTPS uses the standard library `http.client` with INT-020's `truststore` context.

Live check owed: no live Salesforce call was made here. Venkat's one `dlpp login --method sf-cli --alias <alias>` against a real org confirms the user lookup and the prompt.

## Done when

- Login through `sf`, org and user verified, leaf bound after typed confirmation: `tests/unit/test_signin_service.py` (`test_login_creates_the_profile_and_the_first_binding`, `test_refused_confirmation_writes_nothing`), `tests/unit/test_cli_signin.py` (`test_typed_confirmation_in_a_terminal`, `test_login_with_confirm_org_binds`, `test_no_terminal_and_no_confirm_org_refuses_and_shows_the_org`).
- Verify blocks a changed org, user or type with exit 12 and writes nothing: `test_verify_blocks_a_changed_org`, `test_verify_blocks_a_changed_user`, `tests/security/test_binding_verification.py`.
- Fixed arguments; token in memory, fetched again on 401: `tests/unit/test_sf_cli.py`, `tests/unit/test_salesforce_transport.py`.
- Plain messages for a blocked app, missing or old `sf`, expired sign-in and unknown alias: `tests/unit/test_sf_cli.py`.
- Salesforce hosts only, no redirect, OS trust store: `tests/unit/test_salesforce_transport.py`; `bootstrap.default_session_opener` uses `trusted_ssl_context`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Security] The CON-10 match uses words Salesforce documents; no real refusal has been captured. A backlog row asks for one.
- [Spec] A second profile on a bound leaf reuses the binding without asking; the binding keeps the first profile's ID. Rebind and connection states come with INT-023.
- [Spec] If writing a first binding fails after the profile was saved (only possible in a race), the profile is archived again and the error shown.
- [Spec] `dlpp verify` on a leaf with several profiles asks for the profile ID rather than picking one.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
