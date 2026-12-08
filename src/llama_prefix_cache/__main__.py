"""Allow `python -m llama_prefix_cache`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
