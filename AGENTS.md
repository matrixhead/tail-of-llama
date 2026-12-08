# AGENTS.md

Rules for agents working in this repository.

## Commits

- **Never commit automatically.** Do not run `git commit`, `git commit --amend`,
  `git tag`, or `git push` unless the user explicitly asks for it in that turn.
- Make the change, verify it, then stop and wait for an explicit instruction to commit.
- Do not stage files "just in case". Leave the working tree for the user to review.

## Tests

- **Do not write tests** and do not add test dependencies or test tooling unless the
  user explicitly asks for them.
- Do not create `tests/`, `test_*.py`, `*_test.py`, `conftest.py`, or fixtures.
- If tests are present in the tree, remove them rather than extending them. This repo
  currently carries no test suite by design.
- Verification is done by running the CLI and checking real behaviour, not by adding
  a test suite.

## Project

- `llama-prefix-cache`: a reverse proxy and persistent prefix cache in front of stock
  `llama-server`. No patches or forks of `llama.cpp`.
- Package under `src/llama_prefix_cache/`, entry point `llama-prefix-cache`.
- `KNOWLEDGE.md` is local research notes and is intentionally git-ignored.
