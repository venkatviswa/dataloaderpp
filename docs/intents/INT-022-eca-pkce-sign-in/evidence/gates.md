# INT-022 gate run

Code in one commit: c1ee1bd. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 15, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh` passed 10 of 11 gates. Tests: 4,448 passed, 2 skipped, 5 deselected (112 new; one more CLI test added before the commit, 4,449 in all). mypy strict (173 source files), ruff, import contracts, core branch coverage (99%), the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI.

GitHub Actions: not run (stopped since Dec 13); INT-022 is listed in docs/delivery/ci-owed.md.

No new library. No live Salesforce call: the token endpoint and the org answer through fake connections, and a fake browser follows the sign-in to the real loopback listener on 127.0.0.1 (tests marked `loopback`; every other address stays blocked).

Live run owed: Venkat's `dlpp login --method pkce` against his Developer Edition org with the client's External Client App (callback `http://127.0.0.1:1717/callback`, scopes `api refresh_token`).

## Done when

- Login, binding after confirmation, keyring reference only: `tests/unit/test_signin_pkce.py::test_login_binds_and_keeps_only_a_keyring_reference`, `tests/unit/test_cli_signin.py::test_pkce_login_binds_and_prints_the_url`.
- URL printed with no browser; https hint; pasted address: `tests/unit/test_pkce_flow.py` (`test_no_browser_prints_the_url_and_still_listens`, paste cases), `test_paste_prompt_only_in_a_terminal`.
- State, redirect, token hosts and identity path checked; failures write nothing and revoke: `test_pkce_flow.py` redirect cases, `test_oauth_client.py::test_grant_checks_refuse_a_bad_answer`, `test_signin_pkce.py` refusal cases, `tests/security/test_pkce_secrets.py`.
- verify and the reads on a PKCE profile: `test_verify_resumes_from_the_keyring`, `test_connect_resumes_and_never_binds`, `test_reads_resume_a_pkce_profile`.
- Red run: `red-run.md`.

## Review (docs/REVIEW.md, three passes)

No Important findings. Nits:

- [Security] The sign-in address printed on stderr carries the consumer key, a public client ID. It has to, so the person can open it themselves with `--no-browser`; it never reaches stdout, logs or the registry outside the profile row.
- [Security] Disconnecting or archiving a browser sign-in profile deletes the keyring entry but doesn't revoke the refresh token at Salesforce; added to the backlog.
- [Quality] The receiver keeps the first `/callback` request only; a second one (a reload) gets the same page and is ignored.

## CI

Cleared by Gate run 49629079689 on 19b96a9, green on Linux, Windows and macOS (docs/delivery/ci-owed.md).
