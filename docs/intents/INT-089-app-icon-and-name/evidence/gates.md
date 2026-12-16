# INT-089 gate run

Code in one commit: 2565674. Cloud workspace, Linux x86_64, CPython 3.14.6, Dec 16, 2026: `QT_QPA_PLATFORM=offscreen bash scripts/check.sh`, run in a clean worktree of 2565674, passed 10 of 11 gates. Tests: 5,513 passed, 2 skipped, 5 deselected. Core branch coverage 99%. mypy strict on Linux, and with `--platform win32` and `--platform darwin`, all clean. ruff, import contracts, the model allowlist, the deny-list scan and the secret scan green. The dependency audit is blocked in this workspace (api.osv.dev refused by network policy) and runs in CI. A first run caught `tests/unit/test_spike_spec.py` failing on Windows cases, because the spec now builds the version resource from PyInstaller, which tests don't install; the test now runs the spec with a stand-in for that module, fixed in the commit.

Scope check: 33 files changed, 0 out of scope. Secret scan of 2565674: 0 findings.

GitHub Actions: not run yet (each push needs Venkat's yes). Listed on docs/delivery/ci-owed.md. The packaging job on Windows and macOS, which builds the EXE with the ICO and version resource and the bundle with the ICNS and names, is the last Done when item.

No new library. The icon files are Venkat's own B-Midnight art, used unchanged. Synthetic data only. No Salesforce call.

## Checked by

- Every size from 16 to 512 px ships and the window icon carries each one; the app is named DataLoader++ with that icon: `tests/gui/test_app_icon.py::test_every_size_of_the_art_ships_with_the_package`, `::test_the_window_icon_carries_every_size`, `::test_the_app_is_named_dataloader_plus_plus`.
- Sharp at the screen's pixel ratio: `::test_a_pixmap_is_drawn_at_its_place_and_screen_scale`.
- Header 24 px before the wordmark, About 64 px: `::test_the_header_shows_the_icon_before_the_wordmark`, `::test_about_shows_the_icon`.
- Packaging: `::test_the_spec_gives_the_bundle_and_the_exe_their_icon_and_names`, and with the spec run on stand-ins, `tests/unit/test_spike_spec.py::test_windows_programs_carry_a_version_resource_named_dataloaderpp`, `::test_macos_bundle_is_named_dataloaderpp_with_its_identifier`.
- Red run: `red-run.md`. Home on Standard and Dark and About were drawn offscreen and the icon looked right; the Dock, Cmd-Tab and taskbar need his hand test or a packaged run.
