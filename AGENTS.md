# AGENTS.md

- **Never commit automatically.** No `git commit`, `--amend`, `tag`, or `push` unless the user explicitly asks in that turn. Verify, then stop and wait.
- **No tests.** Don't create tests, test files/dirs, or test dependencies unless the user explicitly asks. Remove existing tests instead of extending them. Verify by running the CLI.
- `KNOWLEDGE.md` is local research notes and stays git-ignored.
- **Keep `log.md` current.** Whenever a design decision is made or changed, append an entry to `log.md` (date, decision, rationale, status). Never rewrite or delete past entries; mark old ones superseded.
