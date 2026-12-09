.PHONY: check format lint typecheck

check: lint typecheck

lint:
	uv run ruff check .

typecheck:
	uv run ty check

format:
	uv run ruff format .
	uv run ruff check --fix .
