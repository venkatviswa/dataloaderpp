# scripts/ain

Small standard-library checks that came with ain-kit. ain-kit never runs them for you and installs no git hooks; call them from `scripts/check.sh`, a pre-commit hook or CI if you want them. `ain init --update` keeps these files current; delete one to stop using it.

| Script | What it checks | Typical call | Exit codes |
|---|---|---|---|
| `check_scope.py` | Every changed file is in the current intent's Files that change or Departures (docs/, CHANGELOG.md, BUILD_PLAN.md and README.md are always allowed). An intent without that section is skipped. | `python scripts/ain/check_scope.py --staged` before a commit; `--base origin/main --head HEAD` in CI | 0 in scope or skipped, 1 out of scope, 2 usage, 3 refused |
| `scan_secrets.py` | High-signal credentials: AWS, GitHub, Slack, Stripe, Google, Anthropic and OpenAI keys, Salesforce access and refresh tokens, `force://` SFDX auth URLs, private key blocks and quoted `password = "..."` style assignments. Output never shows the value. | `python scripts/ain/scan_secrets.py --staged` before a commit; `--tracked` in `scripts/check.sh`; `--base origin/main --head HEAD` in CI | 0 clean, 1 findings, 2 usage or git error |
| `sf_guard.py` | A Claude Code hook, not a check: blocks the agent's Salesforce writes (data create/update/delete/upsert/import, apex run, deploys, org and package changes, `sf api` writes, `curl` posts to Salesforce) and live tests (`pytest -m live`, `--live`, `*LIVE*=1`) unless the person approves the session. Read-only `sf` commands pass. | Wired by `ain init --with sf-guard` in `.claude/settings.json`; try a command with `python scripts/ain/sf_guard.py --check "sf org list"` | 0 allowed, 2 blocked |

To silence a false alarm in `scan_secrets.py`, add `nosecret` to that line or a path glob to `.secretsignore`.

`ain close-intent` runs the scope check on the intent's commit by itself. To turn it off for one intent, delete that intent's Files that change section; for every new intent, delete the section from `docs/intents/_template/intent.md`.

## Salesforce write guard

`sf_guard.py` runs only inside Claude Code, only if `.claude/settings.json` lists it; your own terminal and git are never affected. When it blocks a command it prints the session id. To allow Salesforce writes and live tests for that one session, run in your own terminal, in the project folder:

```bash
printf 'session: <id>\n' > .claude/sf-guard-approval
```

Delete the file to take the approval back (it is in `.gitignore`). Set `AIN_SF_GUARD=off` in the environment to turn the guard off, or remove its entry from `.claude/settings.json`. The agent can't write the approval file, the settings files or the guard itself. It is a seatbelt, not a sandbox: a program the agent writes can still call Salesforce, so keep live credentials out of reach too.

To add it to a project made without `--with sf-guard`, put this in `.claude/settings.json` (merge it into an existing `hooks` block). The hook needs `python3` 3.9 or later on the PATH:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit",
        "hooks": [
          { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/scripts/ain/sf_guard.py\"" }
        ]
      }
    ]
  }
}
```

Adapted from github.com/bashebr/ai-native-sdlc (MIT License, Copyright (c) 2026 AI-Native SDLC contributors). The license text is in `scripts/ain/LICENSE-ai-native-sdlc`.
