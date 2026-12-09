# AGENTS.md

- **Never commit automatically.** No `git commit`, `--amend`, `tag`, or `push` unless the user explicitly asks in that turn. Verify, then stop and wait.
- **No tests.** Don't create tests, test files/dirs, or test dependencies unless the user explicitly asks. Remove existing tests instead of extending them. Verify by running the CLI.
- **Signatures only, no implementation.** For now, write classes and function signatures with fields/types only — no bodies, no logic (use `...`). Do not add implementation code until this line is removed from `AGENTS.md`.
- **Review with a standing subagent.** Keep one reviewer subagent in place and continue it across reviews; don't spawn a fresh one each time. Use it to review work (design, correctness, consistency with `log.md` and `AGENTS.md`) before calling it done. Report its findings; don't commit on them without an explicit instruction.
- `KNOWLEDGE.md` is local research notes and stays git-ignored.
- **Keep `log.md` current.** Whenever a design decision is made or changed, append an entry to `log.md` (date, decision, rationale, status). Never rewrite or delete past entries; mark old ones superseded.
