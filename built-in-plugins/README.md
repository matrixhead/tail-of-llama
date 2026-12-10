# Built-in plugins

```
built-in-plugins/
├── clients/
│   └── open-code/
├── stores/
│   └── qwen4_store/
```

Subdirectories group plugins by the extension point they fill. Each leaf is
meant to be a standalone distribution with its own `pyproject.toml`, built and
released with the host but installed independently, so plugin dependencies
(compression libraries, C extensions) never reach users who do not ask for
them. `clients/open-code/` has that shape; `stores/qwen4_store/` is still the
working script set, file for file.

A plugin registers itself under an entry-point group of its kind:
`llama_prefix_cache.clients` and `llama_prefix_cache.stores`. Neither group has
a loader in the host yet; that is a later step.

Kept out of `src/` deliberately: code inside `src/llama_prefix_cache/` ships in
the host wheel, which must stay pure Python with no runtime dependencies beyond
what `pyproject.toml` already lists.
