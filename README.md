# tail-of-llama

Persistent, restart-safe prefix caching for **stock** [`llama.cpp`](https://github.com/ggml-org/llama.cpp)
servers.

Agentic clients re-send the same large block of tool definitions and system prompt on every
turn. On a laptop GPU that block is the dominant cost of the first token — and it is paid
again after every restart. `tail-of-llama` sits in front of `llama-server`, stores the
expensive state on disk, and puts it back before the model starts working.

No patches, no forks, no custom `llama.cpp` build.

> Status: the streaming pass-through proxy works. Save/restore and the cache engine are next.

## Why

- `llama-server` keeps a prefix cache **in RAM** and only for a live slot.
- It can save/restore a slot to disk, but nothing drives it: no LRU, no session keying, no
  restore on boot, no warming.
- Hybrid / recurrent models cannot rewind state, so a wrong or missing restore means a full
  re-prefill — tens of seconds on constrained hardware.

## Requirements

- Python 3.11+
- A recent stock `llama-server` binary (the `backend` path in config; see `example/backends/`)
- Its `/slots` save/restore endpoints available

## Install

Once published:

```sh
uv tool install tail-of-llama
# or add it to a project
uv add tail-of-llama
```

Until then, run it from a checkout:

```sh
uv sync
uv run tail-of-llama --help
```

## Usage

```sh
tail-of-llama serve
```

To clear the cache database and saved slot files:

```sh
tail-of-llama reset
```

The project works in the current directory: the default config is `./config.toml`, the default
index database is `./cache.db`, and the default store directory (slot files) is `./store`, all
relative to where you run it. `example/` is a ready-to-copy working directory with that layout.

```toml
host = "127.0.0.1"
port = 8080
path = "store"
db = "cache.db"
store_plugin = "dummy"
client_plugins = ["open-code"]

[backend]
path = "backends/b1234/llama-server"

[backend.args]
"-m" = "models/model.gguf"
"-c" = 65536
"-np" = 1
```

Flags beat the file, the file beats built-in defaults. Use `--config PATH` to read a
different file; a missing file just means defaults. Unknown keys are rejected so typos
cannot pass silently.

The supervisor owns the backend: it launches the `[backend]` binary itself on
`127.0.0.1:8081` with your `[backend.args]` flags (keys are literal flags: `"-m"`,
`"--cache-reuse"`; `true` is a bare flag, `false` omits it, a list repeats it) plus
supervisor-injected `--host`, `--port`, and `--slot-save-path` pointed at `path`
(`store/` by default), and stops it on shutdown. `backend.path` is required; the model is
just `"-m"` inside `[backend.args]`. Raw `--backend-arg` values append after the named flags
as an escape hatch. By convention,
`example/backends/` holds downloaded llama.cpp releases side by
side (e.g. `backends/b1234/llama-server`); switching release is editing the `backend`
path and restarting. Release trees are gitignored.

Planned:

```sh
tail-of-llama status
tail-of-llama warm
tail-of-llama prune --dry-run
```

## Design principles

- **Stock only.** Only public `llama-server` HTTP endpoints; no source patches.
- **Exact tokens, not guesses.** Cache keys are token sequences, not normalized text.
- **Fail loud.** A state that does not match should cold-prefill and say so, never return
  silently wrong output.
- **Bounded disk.** Explicit budget, LRU eviction, orphan cleanup.
- **Zero config first.** Per-client adapters are opt-in, not required.

## Development

The toolchain is the Astral stack: `uv` for environments, `ruff` for linting and
formatting, `ty` for type checking. All three are dev-only dependencies.

```sh
uv sync          # create the environment and install dev tools
make check       # ruff check + ty check
make format      # ruff format + autofix
make lint        # ruff check only
make typecheck   # ty check only
```

## Layout

```
src/tail_of_llama/
  cli.py          command-line entry point
  app.py          plugin wiring
  proxy.py        streaming pass-through proxy
  backend/
    backend.py    inference backend seam
    llama.py      llama-server backend
```

## License

TBD.
