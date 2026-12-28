# Built-in plugins

```
built-in-plugins/
├── clients/
│   └── open-code/
├── stores/
│   ├── dummy/
│   └── qwen4_store/
```

Subdirectories group plugins by the extension point they fill. Each packaged
leaf is a path dependency with its own `pyproject.toml` and entry-point group
(`tail_of_llama.clients` or `tail_of_llama.stores`). The host declares
`dummy-store` and `open-code` as dependencies, so `uv sync` and
`uv tool install tail-of-llama` install them automatically; the host
discovers them through entry points with no separate install step.

`clients/open-code/` and `stores/dummy/` have that shape. `stores/qwen4_store/`
is still the working script set, file for file, not yet packaged.

Kept out of `src/` deliberately: code inside `src/tail_of_llama/` ships in
the host wheel, which must stay pure Python with no runtime dependencies beyond
what `pyproject.toml` already lists.
