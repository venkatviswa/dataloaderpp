# Intents closed on local checks

GitHub Actions stopped starting jobs on Dec 13, 2026 (the account's included minutes are
used up). Venkat chose to keep building: an intent closes on the full local gate
(`bash scripts/check.sh`, every gate but the dependency audit, which needs CI) and is
listed here as owing a CI run. Nothing is pushed that would start Actions until Venkat
says CI is back. Then one Gate run on Linux, plus a Windows and macOS run, covers the
list: fill in the run for each row it cleared. `scripts/build_status.py` shows every row
without a run as owing CI.

| Intent | Closed on | Local gate commit | Cleared by CI run |
|---|---|---|---|
| INT-017 | 2026-12-13 | b64d75a | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-019 | 2026-12-13 | 06b6aed | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-050 | 2026-12-13 | 0845f44 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-010 | 2026-12-13 | 2f39c35 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-051 | 2026-12-13 | d2febc7 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-048 | 2026-12-13 | 5179071 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-024 | 2026-12-13 | 1a2fa4c | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-026 | 2026-12-13 | d38025b | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-027 | 2026-12-13 | 046e2aa | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-028 | 2026-12-13 | 25a05dd | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-029 | 2026-12-13 | d970816 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-033 | 2026-12-13 | f2d0bd6 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-034 | 2026-12-13 | c6b80d8 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-035 | 2026-12-13 | 652235f | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-041 | 2026-12-13 | ad6b9f3 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-039 | 2026-12-13 | 7eb3763 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-036 | 2026-12-14 | 7b3f68a | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-037 | 2026-12-14 | 88e3d0f | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-038 | 2026-12-14 | 0b26d92 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-040 | 2026-12-14 | 3e15ccc | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-045 | 2026-12-14 | 2980fa8 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-012 | 2026-12-14 | d1fd9e5 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-030 | 2026-12-14 | f959d3c | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-003 | 2026-12-14 | 29c1123 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-013 | 2026-12-14 | 44e123b | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-014 | 2026-12-14 | 1e33fde | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-018 | 2026-12-14 | 7321335 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| Review fix (INT-009, 010, 015, 017, 018, 051) | 2026-12-14 | 382c47d | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-018 addition: Import recipe | 2026-12-14 | 28088f3 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-052 | 2026-12-14 | e21ec9b | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| Encoding follow-up (cp1252, preference list) | 2026-12-14 | bfec353 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-053 | 2026-12-14 | dbeb87f | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS |
| INT-020 | 2026-12-14 | bb9aa55 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: Keyring backends differ by platform; tests use fakes |
| INT-021 | 2026-12-14 | c2b2b1b | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: `sf` lookup differs on Windows (`sf.cmd`); tests use a fake runner |
| INT-054 | 2026-12-14 | 7debda9 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: Fusion and fonts look different on Windows and macOS; the width checks run on each |
| INT-032 | 2026-12-15 | fabf292 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: File times and owner-only folders differ on Windows; tests use fakes for Salesforce |
| INT-022 | 2026-12-15 | c1ee1bd | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: Loopback listening and the default browser differ on Windows and macOS; tests use a fake browser and fakes for Salesforce |
| INT-025 | 2026-12-15 | bf23123 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The rail and the Query page draw differently under Fusion on Windows and macOS; tests use a scripted reader for Salesforce |
| INT-023 | 2026-12-15 | 6b3897a | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The Connect and Rebind dialogs and the worker thread draw and run differently under Fusion on Windows and macOS; tests use fake sign-in openers for Salesforce |
| INT-031 | 2026-12-15 | 2537f20 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The Map and Validate pages and the validation worker thread draw and run differently under Fusion on Windows and macOS; tests use a fake schema and record finder for Salesforce |
| INT-055 | 2026-12-15 | 1298965 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The banding, list popups (see-through except on X11), check-box ticks and the Environment Manager menus draw differently under Fusion on Windows and macOS |
| INT-042 | 2026-12-15 | f8a36a1 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The Jobs page and its refresh timer draw and run differently under Fusion on Windows and macOS; jobs come from the job services with fake Salesforce clients |
| INT-043 | 2026-12-15 | ee557ec | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The Advisor page's spin boxes, operation boxes and worker draw and run differently under Fusion on Windows and macOS; describes and limits are fakes |
| INT-056 | 2026-12-15 | 555eba0 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: Inter, the grid header painting and the dock hiding draw and run differently under Fusion on Windows and macOS |
| INT-057 | 2026-12-15 | ddf9389 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The step tracker's painting, the file dialog and the quiet header buttons draw differently under Fusion on Windows and macOS; Quick offline import reads real CSV, XLSX and Parquet files on each OS |
| INT-058 | 2026-12-15 | 33b582f | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The page's tabs, chips, "…" menu and tree icons draw differently under Fusion on Windows and macOS; sign-in runs through the fake Salesforce CLI only |
| INT-059 | 2026-12-15 | 7321ee3 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The step cards, status marks and tinted preview cells draw differently under Fusion on Windows and macOS |
| INT-060 | 2026-12-15 | 7f02895 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The editor's gutter, highlighting and completion popup, the chips and the safety card draw differently under Fusion on Windows and macOS; the monospace font differs per OS |
| INT-061 | 2026-12-15 | 7274fef | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The method cards, step marks, warning cards and the dialogs fitted to each state draw differently under Fusion on Windows and macOS; the monospace font in the details differs per OS |
| INT-062 | 2026-12-15 | eb23f5d | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The status chips, the Connect view's arrows and the drag with a real mouse or trackpad draw and behave differently under Fusion on Windows and macOS; scroll bars there overlay the lists, so the arrow ends may sit closer to the items |
| INT-063 | 2026-12-15 | cd1718d | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The tiles' icons, the quality bar's rounded ends and the washed cells draw differently under Fusion on Windows and macOS; the navigator's painted rows and chips use the platform font metrics |
| INT-064 | 2026-12-15 | 133239b | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The history rows, the state chips and the timeline rail are painted with the platform font metrics; the underlined tabs and the stage chips draw differently under Fusion on Windows and macOS |
| INT-065 | 2026-12-15 | a0bade6 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The decision summary icons, the card chips and the expandable cards draw with the platform font metrics; the flat toggle buttons and the scroll area look different under Fusion on Windows and macOS |
| INT-044 | 2026-12-15 | bc343a9 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The stepper chips, tiles, banners and the Approve card draw with the platform font metrics; the worker's import and check timing and the scroll areas behave differently under Fusion on Windows and macOS |
| INT-067 | 2026-12-15 | 56e04e8 | Run 49629079689 on 19b96a9, green on Linux, Windows and macOS. Owed for: The whole point of this intent: the Gate on Windows x64 (wide Parquet, mypy, any test the crash hid) and macOS arm64 (Tab to drop-downs, mapping drags, the 1,440 fit). Run 49622937534 on eadb0f1: Linux and macOS green; Windows fixes in 56e04e8 await the next run |
| INT-066 | 2026-12-15 | bf7fdcd | Run 49642813667 on ac8dbea, green on Linux, Windows and macOS |
| INT-068 | 2026-12-15 | 31ac0a7 | Run 49658335134 on 7814b49, green on Linux, Windows and macOS |
| INT-069 | 2026-12-15 | 0b1b7ff | Run 49658335134 on 7814b49, green on Linux, Windows and macOS |
| INT-076 | 2026-12-15 | 812abac | Run 49683378870 on 67dc670, green on Linux, Windows and macOS |
| INT-077 | 2026-12-15 | 5430774 | Run 49683378870 on 67dc670, green on Linux, Windows and macOS |
| INT-071 | 2026-12-16 | 469a9e7 | Run 49696664334 on c500ff5, green on Linux, Windows and macOS |
| INT-072 | 2026-12-16 | 59fbd29 | Run 49696664334 on c500ff5, green on Linux, Windows and macOS |
| INT-073 | 2026-12-16 | 97f2b0b | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-074 | 2026-12-16 | 8ba8e86 | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-075 | 2026-12-16 | 5b1c6da | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-078 | 2026-12-16 | 457fdfd | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-079 | 2026-12-16 | 0489591 | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-081 | 2026-12-16 | f0ca858 | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-080 | 2026-12-16 | 55dbf2d | Run 49791382967 on ff58990, green on Linux, Windows and macOS |
| INT-082 | 2026-12-16 | 7225f49 | Run 49812163927 on c603afb, green on Linux, Windows and macOS |
| INT-083 | 2026-12-16 | 0c17e43 | Run 49812163927 on c603afb, green on Linux, Windows and macOS |
| INT-084 | 2026-12-16 | 5b958e6 | Run 49812163927 on c603afb, green on Linux, Windows and macOS |
| INT-085 | 2026-12-16 | 041bc21 | Run 49827019117 on 7f75b3a, green on Linux, Windows and macOS |
| INT-086 | 2026-12-16 | 53adc8c | Run 49866390930 on 290050e, green on Linux, Windows and macOS |
| INT-087 | 2026-12-16 | 045d357 | Run 49866390930 on 290050e, green on Linux, Windows and macOS |
| INT-088 | 2026-12-16 | 90dbc97 | Run 49866390930 on 290050e, green on Linux, Windows and macOS |
| INT-089 | 2026-12-16 | 2565674 | Run 49866390930 on 290050e, green on Linux, Windows and macOS; packaging run 49866445701 built on Windows and macOS |
| INT-090 | 2026-12-16 | 0c3018d | Run 49929229585 on d467968, green on Linux, Windows and macOS |
| INT-091 | 2026-12-16 | 0443d7b | Run 49929229585 on d467968, green on Linux, Windows and macOS |
| INT-092 | 2026-12-16 | 4f61ebc | Run 49929229585 on d467968, green on Linux, Windows and macOS |
| INT-093 | 2026-12-17 | 987555c | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-094 | 2026-12-17 | fa0967f | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-095 | 2026-12-17 | fea8b3c | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-096 | 2026-12-17 | 09e4cb5 | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-097 | 2026-12-17 | ece6e15 | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-098 | 2026-12-17 | 028b135 | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-099 | 2026-12-17 | 1f1c10b | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-100 | 2026-12-17 | 91ad5fd | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-101 | 2026-12-17 | 0e4eaef | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-102 | 2026-12-17 | f51ecc1 | Run 50035025982 on 5eb8b19, green on Linux, Windows and macOS |
| INT-103 | 2026-12-17 | e4e1ef9 | Run 50047614957 on 71a65cd, green on Linux, Windows and macOS |
| INT-104 | 2026-12-17 | 1c08b53 | Run 50047614957 on 71a65cd, green on Linux, Windows and macOS |
| INT-105 | 2026-12-17 | 557d462 | Run 50047614957 on 71a65cd, green on Linux, Windows and macOS |
| INT-106 | 2026-12-17 | 3f37af1 | Run 50047614957 on 71a65cd, green on Linux, Windows and macOS |
| INT-107 | 2026-12-17 | 94fd283 | Run 50058680073 on 1324b9a, green on Linux, Windows and macOS |
| INT-108 | 2026-12-17 | e7b39be | Run 50100664141 on 17f89aa, green on Linux, Windows and macOS |
| INT-109 | 2026-12-17 | d6d7b21 | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-110 | 2026-12-17 | 54b68ea | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-111 | 2026-12-17 | 6e2bf0c | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-112 | 2026-12-17 | ea28f5f | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-113 | 2026-12-17 | 18a86de | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-114 | 2026-12-17 | 0a09125 | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-115 | 2026-12-17 | eeb7779 | Run 50133811761 on 5c369c5, green on Linux, Windows and macOS (run 50128625295 on 16b8e01 green except the headless job, fixed in 5c369c5) |
| INT-116 | 2026-12-19 | ce0016d | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-117 | 2026-12-19 | a0f9b57 | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-118 | 2026-12-19 | 0a1a141 | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-119 | 2026-12-19 | f955c7c | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-120 | 2026-12-19 | 53ed3ba | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-121 | 2026-12-19 | fdaf47f | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-122 | 2026-12-19 | 214544a | Run 50448454996 on feeecf9, green on Linux, Windows and macOS (runs 50440960466 on e666814 and 50444827060 on c494176 green except Windows tests that assumed POSIX file modes, fixed in c494176 and feeecf9) |
| INT-123 | 2026-12-20 | 5639a5e | Run 50644838548 on 9f53b26, green on Linux, Windows and macOS |
| INT-124 | 2026-12-20 | e676f3e (part a aea2513) | Run 50672288922 on 12a2ea8, green on Linux, Windows and macOS |
| INT-130 | 2026-12-20 | 1d169a2 | Run 50672288922 on 12a2ea8, green on Linux, Windows and macOS |
| INT-131 | 2026-12-21 | 6e9071e | Run 50911468856 on 14919b1, green on Linux, Windows and macOS |
| INT-046 | 2026-12-22 | 5b50cb4, 1db15e3 | Preview build run 51053261591 on 355b311 built Windows and macOS; Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-049 | 2026-12-22 | b08fb27 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-127 | 2026-12-22 | 33a9895 | Run 50970189433 on 1072d4a, green on Linux, Windows and macOS |
| INT-132 | 2026-12-22 | 33a9895 | Run 50970189433 on 1072d4a, green on Linux, Windows and macOS |
| INT-133 | 2026-12-25 | 9986cc8, 1c7c8db | Run 51951465375 on 887f27e, green on Linux, Windows and macOS |
| INT-134 | 2026-12-25 | 875dfc6, 887f27e | Run 51951465375 on 887f27e, green on Linux, Windows and macOS |
| INT-135 | 2026-12-25 | 596e83f, dd72e38 | Run 51951465375 on 887f27e, green on Linux, Windows and macOS |
| INT-136 | 2026-12-26 | d5fb3eb | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-137 | 2026-12-26 | 183b328 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-138 | 2026-12-26 | 3443140 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-139 | 2026-12-26 | 5a4e4ac | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-140 | 2026-12-26 | 1b5a00f | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-141 | 2026-12-26 | 4c93a40 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-142 | 2026-12-26 | e73c044 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-143 | 2026-12-26 | 176b580 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-144 | 2026-12-26 | ee3e549, 486f827 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-145 | 2026-12-26 | 337a16e | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-146 | 2026-12-26 | ba62e2b | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-147 | 2026-12-26 | 78119ad | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-128 | 2026-12-26 | b9c2c74 | Run 51990380742 on 78119ad, green on Linux, Windows and macOS |
| INT-143 | 2026-12-26 | 42ac6a6 (strict load fix) |  |
| INT-147 | 2026-12-26 | 9141db2, 647b583, fe71f86, dd06dd4 (board 44 follow-ups) |  |
| INT-148 | 2026-12-26 | 6609f56 |  |
| INT-149 | 2026-12-26 | 66d8806 |  |
| INT-151 | 2026-12-26 | 66d8806 |  |
| INT-152 | 2026-12-26 | 3a90e23 |  |
| INT-150 | 2026-12-26 | c5db437, a2a2f6c |  |
| INT-132 | 2026-12-26 | 8805ce9 (merged into build/0.6.0) |  |
