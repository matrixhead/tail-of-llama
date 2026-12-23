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
(`llama_prefix_cache.clients` or `llama_prefix_cache.stores`). The host declares
`dummy-store` and `open-code` as dependencies, so `uv sync` and
`uv tool install llama-prefix-cache` install them automatically; the host
discovers them through entry points with no separate install step.

`clients/open-code/` and `stores/dummy/` have that shape. `stores/qwen4_store/`
is still the working script set, file for file, not yet packaged.

Kept out of `src/` deliberately: code inside `src/llama_prefix_cache/` ships in
the host wheel, which must stay pure Python with no runtime dependencies beyond
what `pyproject.toml` already lists.
