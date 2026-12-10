# Built-in plugins

```
built-in-plugins/
├── stores/          # Store implementations, e.g. qwen4_store/
└── ...
```

Subdirectories group plugins by the extension point they fill. Each leaf is
meant to be a standalone distribution with its own `pyproject.toml`, built and
released with the host but installed independently, so plugin dependencies
(compression libraries, C extensions) never reach users who do not ask for
them. No leaf meets that shape yet: `stores/qwen4_store/` is still the working
script set, file for file.

A store plugin will register itself under the `llama_prefix_cache.stores`
entry-point group. Neither the group nor the loader that reads it exists yet;
that is a later step.

Kept out of `src/` deliberately: code inside `src/llama_prefix_cache/` ships in
the host wheel, which must stay pure Python with no runtime dependencies beyond
what `pyproject.toml` already lists.
