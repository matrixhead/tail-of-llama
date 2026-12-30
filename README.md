# tail-of-the-llama

Runs and manages a [`llama-server`](https://github.com/ggml-org/llama.cpp) for you:
one config picks the build and model, the KV cache survives restarts, and the server
sleeps when idle.

- **One directory, many setups.** Keep any number of `llama.cpp` builds and models side
  by side; a single `config.toml` selects the binary, the model, and its flags. Switching
  setups is a two-line edit and a restart.
- **Persistent prefix cache.** Prompt prefixes persist across restarts.
- **Hibernation.** After `hibernate_minutes` without requests, `llama-server` is stopped.
  The next request restarts it, then runs.
- **Prompt rewriting (WIP).** Client plugins (`client_plugins`, e.g. `open-code`) recognize
  their own requests and may rewrite the rendered prompt before it is tokenized.

## Layout

`example/` is a template working directory:

```
.
├── config.toml
├── cache.db                      # prefix index (created on first run)
├── store/                        # saved slot state (created on first run)
├── backends/
│   ├── b1-72a780e/               # one llama.cpp release per folder
│   │   └── llama-server
│   └── b1234/
│       └── llama-server
└── models/
    └── Qwen4-35B-A3B-UD-IQ2_XXS/
        └── Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf
```

## Config

```toml
host = "127.0.0.1"               # proxy listen address
port = 7071
store_plugin = "default"
client_plugins = []
path = "store"                   # slot state directory
db = "cache.db"                  # prefix index
hibernate_minutes = 60           # idle time before llama-server is stopped
prune_interval_seconds = 300.0   # seconds between LRU prune passes
max_store_size_gb = 7.0          # store size limit in GiB

[backend]
path = "backends/b1-72a780e/llama-server"

[backend.args]
"-m" = "models/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
"-c" = 32768
"-np" = 1
"--jinja" = true
"--sleep-idle-seconds" = 60
```

## Install

Requires Python 3.11+, [`uv`](https://docs.astral.sh/uv/), and a `llama-server` binary.

```sh
uv sync
```

## Run

```sh
cd /path/to/workdir
uv run --project /path/to/tail-of-the-llama totl serve
```

Point clients at `http://127.0.0.1:7071/v1`. `totl reset` deletes `cache.db`
and everything in `store/`.
