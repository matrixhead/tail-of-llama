# tail-of-llama

Runs and manages a [`llama-server`](https://github.com/ggml-org/llama.cpp) for you:
one config picks the build and model, the KV cache survives restarts, and the server
sleeps when idle.

- **One directory, many setups.** Keep any number of `llama.cpp` builds and models side
  by side; a single `config.toml` selects the binary, the model, and its flags. Switching
  setups is a two-line edit and a restart.
- **Persistent prefix cache.** After each request the slot's KV state is saved to `store/`
  and indexed in `cache.db` by token prefix. The next request is tokenized, the longest
  stored prefix is looked up, and its state is restored into the slot before the request
  is forwarded, so only the unseen tail is prefilled. Cached state survives restarts.
- **Hibernation.** After `hibernate_minutes` without requests, `llama-server` is stopped.
  The next request restarts it, restores the cached prefix, then runs.
- **Prompt rewriting (WIP).** Client plugins (`client_plugins`, e.g. `open-code`) recognize
  their own requests and may rewrite the rendered prompt before it is tokenized.

## Layout

`example/` is a ready-to-copy working directory:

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
port = 18080
store_plugin = "default"
client_plugins = []
path = "store"                   # slot state directory
db = "cache.db"                  # prefix index
hibernate_minutes = 60           # idle time before llama-server is stopped

[backend]
path = "backends/b1-72a780e/llama-server"

[backend.args]
"-m" = "models/Qwen4-35B-A3B-UD-IQ2_XXS/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
"-c" = 4096
"-np" = 1
"--jinja" = true
"--sleep-idle-seconds" = 60
```

- Paths are relative to the working directory. Defaults: `./config.toml`, `./store`,
  `./cache.db`.
- `[backend.args]` keys are literal `llama-server` flags: `true` is a bare flag, `false`
  omits it, a list repeats the flag. `--host`, `--port`, and `--slot-save-path` are
  injected by the supervisor; do not set them.
- Precedence is CLI flag > file > default. `--config PATH` selects another file, a
  missing file means defaults, and unknown keys are rejected.
- Plugins may also live in the working directory as packages under `plugins/` (folder
  name is the plugin `NAME` with `-` replaced by `_`, class exposed from its
  `__init__.py`); they are discovered alongside installed plugins and selected by the
  same `store_plugin`/`client_plugins` names.

## Install

Requires Python 3.11+, [`uv`](https://docs.astral.sh/uv/), and a `llama-server` binary.

```sh
uv sync
```

## Run

```sh
cd /path/to/workdir
uv run --project /path/to/tail-of-llama tail-of-llama serve
```

Point clients at `http://127.0.0.1:18080/v1`. `tail-of-llama reset` deletes `cache.db`
and everything in `store/`.
