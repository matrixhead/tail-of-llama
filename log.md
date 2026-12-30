# Design log

## 2026-12-09 — Interceptor shape

- **Decision:** one `Interceptor` class, no subclasses, no methods; `Proxy` holds
  two annotated fields, `incoming` and `outgoing`.
- **Rationale:** the two directions differ in lifetime and failure mode (bounded
  request vs. unbounded stream), but a shared type with one instance per
  direction keeps the seam explicit without a class hierarchy.
- **Status:** stub only (signatures-only phase); fields and hooks TBD. Superseded
  by the entry below (two classes, not one).

## 2026-12-09 — Two interceptor classes

- **Decision:** split into `IncomingInterceptor` and `OutgoingInterceptor`; no
  shared base class, no methods; `Proxy.incoming` and `Proxy.outgoing` are typed
  accordingly.
- **Rationale:** the directions have disjoint lifetimes and invariants, so two
  types keep them from collapsing into one mode-switched class.
- **Status:** stubs only (signatures-only phase); hooks TBD.

## 2026-12-09 — Astral toolchain

- **Decision:** adopt the Astral stack as dev dependencies: `ruff` (lint +
  format) and `ty` (type check), installed via `uv` from `[dependency-groups]`;
  configuration in `pyproject.toml`; `Makefile` targets `check`, `lint`,
  `typecheck`, `format`. Drop `.mypy_cache` from `.gitignore`.
- **Rationale:** one toolchain, one lockfile, no separate virtualenv or
  `requirements-dev.txt`; ruff and ty both read `pyproject.toml`.
- **Status:** active; `make check` passes on the current stubs.

## 2026-12-09 — Engine base class

- **Decision:** add `engine.py` with abstract `Engine(ABC)` and concrete
  `LlamaEngine(Engine)`; both carry only docstrings for now. `B024` is suppressed
  inline on `Engine` until real abstract methods exist.
- **Rationale:** one seam for backend-specific behaviour, so the proxy and cache
  can be written against `Engine` while stock `llama-server` is just the first
  implementation.
- **Status:** stubs only (signatures-only phase); methods TBD.

## 2026-12-09 — Pass-through proxy

- **Decision:** implement the v0.1 proxy. Any method and path is forwarded to
  `--upstream` with the original body streamed up and the response streamed
  back; hop-by-hop headers and `Host` are dropped; the client session runs with
  `auto_decompress=False` so bytes pass through untouched. `serve` gains
  `--upstream`, `--host`, `--port`. Removed the signatures-only rule from
  `AGENTS.md` at the user's instruction so implementation could start.
- **Rationale:** a transparent streaming hop is the smallest thing that can sit
  in front of `llama-server` and the base the cache seam plugs into later.
- **Status:** working; verified end-to-end against a local echo upstream
  (method, path + query, body, and response headers all preserved).

## 2026-12-09 — Signatures-only rule reinstated

- **Decision:** the signatures-only rule stays in `AGENTS.md`, reworded so that
  implementation is written only when explicitly asked. Supersedes the earlier
  note that the rule had been removed. The pass-through proxy and `serve`
  implementation stay as written.
- **Rationale:** keep stubs as the default again; allow code only on request.
- **Status:** active.

## 2026-12-09 — Proxy cut to the bare pass-through

- **Decision:** reduce `proxy.py` to the four required jobs: listen, forward,
  stream back, exit. One `ClientSession` per request (no keep-alive pool), whole
  request body buffered, hop-by-hop/`Host` headers skipped, no interceptors
  wired, no CLI defaults in `__init__`.
- **Rationale:** the earlier version's connection reuse, chunked uploads and
  lifecycle hooks were extras the user did not want yet; keep the floor small.
- **Status:** working; verified with a local echo upstream. Interceptor seam is
  left out until the cache work needs it.

## 2026-12-10 — Store seam

- **Decision:** `store.py` holds a `Store` protocol with exactly two methods:
  `save(prefix, source)` and `restore(prefix, dest) -> bool`, both taking a
  `Sequence[int]` of token ids and a `Path`. A miss returns `False` rather than
  raising.
- **Rationale:** start from the two operations the orchestrator actually needs;
  a miss is a normal branch (cold prefill), not an exception. Prefix-keyed
  rather than key-keyed for now, which makes the store token-aware — accepted
  as a first cut, revisitable if a second engine appears.
- **Status:** stub only (signatures, no implementation); `make check` passes.
  Deferred: `close()`, `has()`, on-disk format guard, longest-prefix lookup.

## 2026-12-10 — Store restores the longest prefix, not an exact one

- **Decision:** `restore` returns `int | None` instead of `bool` — the number of
  leading tokens the written state covers. It selects the deepest stored prefix
  of the requested prefix and writes that state whole. `None` means nothing
  matched and `dest` is untouched. `save` is idempotent by prefix. Supersedes
  the exact-match wording above.
- **Rationale:** a request rarely equals a saved node, but it usually extends
  one. A state cannot be truncated, so the store must never trim a node to the
  matched length; it restores the deepest node that is a genuine prefix and the
  caller prefills the remainder. Returning the depth lets the caller skip
  restores that cost more than the prefill they save.
- **Status:** stub only; `make check` passes. Prefix lookup will be a chain hash
  (`h_n = sha256(h_{n-1} || token_n)`), so no plaintext tokens are stored, plus
  a check that the token list embedded in the file header hashes to the matched
  prefix.

## 2026-12-10 — Rung support is a Store subtype, configured at construction

- **Decision:** add `RungStore(Store)` alongside the protocol, with
  `__init__(rung_enabled: bool, rung_size: int)`. `rung_enabled` turns
  intermediate checkpoints ("rungs") on or off; `rung_size` is the minimum
  distance in tokens between kept rungs. Both are fixed for the life of a
  store; `save` and `restore` are unchanged in signature.
- **Rationale:** rung placement is a property of the store, not of a call, so
  it belongs in the constructor rather than in per-call arguments. Subtyping
  keeps the two-method protocol as the only thing the orchestrator knows,
  while the rung-aware implementation can still be selected at wiring time.
- **Status:** stub only (signatures and docstrings); `make check` and
  `ruff format --check` pass. Deferred: whether `rung_size` also floors the
  distance from a conversation end, and whether rungs can be evicted without
  orphaning the endpoints that share them.

## 2026-12-10 — Store owns its directory; rung support is a mode, not a knob

- **Decision:** `Store` is an `ABC` again, with `__init__(path)` holding the
  directory the store owns; `save`/`restore` become abstract methods with the
  signatures already agreed. `RungStore(path, rung_enabled=True)` adds no
  numeric knob: `True` keeps the checkpoint rungs a slot file carries as
  shared nodes in a chain-hash prefix tree, so prompts with a common stem
  store that stem once and diverge above it; `False` copies the file
  unchanged and indexes only its header so `restore` can still answer.
- **Rationale:** a path is state, and a protocol cannot hold state, so the
  seam had to become a base class — which also turns the format guard into a
  real `issubclass` check instead of duck typing. The rung flag is a choice
  of mechanism, not of density: there is no ladder to tune, the depths come
  from the file. `True` is the default because rungs are the reason
  `RungStore` exists; `False` is the explicit opt-out. A store directory
  records which mode wrote it and refuses to open in the other, since chunks
  and slot files are indistinguishable by inspection. Qwen4 uses rungs, and
  its directory must be per model *and* per quantization: IQ2_XXS and IQ4_XS
  share no state, so one directory for both would double every state while
  deduping nothing.
- **Status:** signatures and docstrings only, so the methods raise
  `NotImplementedError` until the packaged qwen4 plugin lands; `make check`
  and `ruff format --check` pass. Deferred: the orchestrator that constructs
  the store, the `--store` override on `serve`, and whether the 4-token twin
  filter stays in the rung walk.

## 2026-12-10 — Drop the on-disk mode guard from the docs

- **Decision:** `RungStore.__init__` documents only what `rung_enabled`
  chooses; the "a directory written one way is refused when opened the other
  way" clause is removed, and no mode marker is planned. Supersedes the
  matching sentence in the entry above.
- **Rationale:** the directory is self-describing (chunks plus an index in
  one layout, whole `.bin` files in the other), so a rule can be derived from
  the contents later if the silent-mismatch case ever bites; writing it into
  the interface now would commit us to metadata we have not needed yet.
- **Status:** docstring only; `make check` passes.

## 2026-12-10 — Built-in plugins live at the repo root, outside `src/`

- **Decision:** first-party plugins live in `built-in-plugins/`, grouped by
  extension point (`built-in-plugins/stores/`), each leaf a standalone
  distribution with its own `pyproject.toml` and a
  `llama_prefix_cache.stores` entry point. Nothing plugin-related goes under
  `src/llama_prefix_cache/`. The working qwen4 store moved from
  `local-inference/qwen4-store/` to `built-in-plugins/stores/qwen4_store/`.
- **Rationale:** code under `src/` ships in the host wheel, so the rung store
  would drag `zstandard` and a C extension (`_chunker.c`) into every install,
  including users who only want the interceptor. A sibling distribution also
  keeps the host wheel `py3-none-any` and its `uv_build` backend pure-Python.
  Built-ins that load through the same entry point as third-party plugins
  exercise the discovery path that would otherwise go untested.
- **Status:** directory layout and the move are done (files verified
  byte-identical by SHA-256). The plugin is still the unmodified working
  script set — `store.py` there is the concrete implementation and still
  collides in name with the host's abstract `store.py`; packaging
  (`pyproject.toml`, `__main__.py`, `cli.py`, `_chunker.c` build) is next.

## 2026-12-10 — Corrections after review of the plugin move

- **Decision:** the ruff exemption for the moved script is scoped to the leaf
  (`per-file-ignores` on `built-in-plugins/stores/qwen4_store/*.py` for
  `B007`, `SIM102`, `SIM115`, `UP031`; `I001`/`F401` fixed outright) instead of
  excluding `built-in-plugins/` wholesale, so new plugin code is still linted.
  `built-in-plugins/README.md` now says the leaf-distribution shape and the
  `llama_prefix_cache.stores` entry point are intended, not current — no such
  entry-point group or loader exists.
- **Rationale:** a directory-wide exclude would have hidden exactly the code
  that must implement the host interface, and every earlier "`make check`
  passes" would have silently meant less. The docs asserted a packaging state
  that the move did not create.
- **Status:** `make check` passes with the narrow ignores. Also corrects the
  previous entry's "concrete implementation" phrasing: the moved `store.py`
  defines `SlotStore`, whole-file content-addressed, not a `Store` subclass —
  it does not yet satisfy `save(prefix, source)` / `restore(prefix, dest)`, and
  it has no rung-off mode. Known breakage from the move, undecided: its
  `DEFAULT_FILES` (`../qwen4-35b-a3b/cache/prefixes`) no longer resolves, and
  the module name `store.py` collides with `src/llama_prefix_cache/store.py`.

## 2026-12-10 — Host lint scope stops at `src/`

- **Decision:** `[tool.ruff] extend-exclude` is `["dist", "built-in-plugins"]`,
  and the per-leaf `per-file-ignores` for `qwen4_store` is gone. The host's
  ruff and ty scope is the host package; each plugin under
  `built-in-plugins/` carries its own tool configuration when it becomes a
  distribution. Supersedes the per-file-ignores decision above.
- **Rationale:** naming one plugin's path, or one plugin's rule codes, in the
  host `pyproject.toml` does not survive the second plugin — every arrival
  would mean another entry, and the entries would encode the quirks of code
  the host does not own. One generic exclusion is the same rule for every
  plugin, and it matches `[tool.ty.src] include = ["src"]`, which already
  ignores anything outside the package.
- **Status:** `pyproject.toml` differs from HEAD by that one line; `make check`
  and `ruff format --check` pass. Consequence, accepted: plugin code is
  unlinted until its own `pyproject.toml` exists.

## 2026-12-10 — `Client` protocol wraps the llama-server HTTP surface

- **Decision:** new `src/llama_prefix_cache/client.py` holds `Client`, a
  `Protocol` for what the cache needs from a running server — `props`,
  `slots`, `save_slot`, `restore_slot`, `tokenize`, `detokenize` — and
  `GenericClient(Client)`, the plain-HTTP implementation, holding only
  `base_url`. Slot calls take a slot number and a bare filename.
- **Rationale:** the store must never speak HTTP, so the calls that move a
  slot file in and out need a seam of their own. Slot endpoints take a
  filename, not a path: the server joins it to its own `--slot-save-path` and
  answers `400` for an absolute path, so the signature carries that constraint
  instead of leaving it to a comment. A protocol keeps the client testable and
  leaves room for builds that expose more than stock llama-server does.
- **Status:** signatures and docstrings only, no bodies; `make check` and
  `ruff format --check` pass. The method set is the minimum for save/restore
  plus the `/props` and tokenizer calls the cache needs to size a prefix.

## 2026-12-10 — `Client` keeps no methods until one is needed

- **Decision:** `client.py` declares `Client(Protocol)` and
  `GenericClient(Client)` with nothing else — no methods, no fields, no
  constructor. Supersedes the method list in the entry above.
- **Rationale:** choosing endpoints, argument shapes, and a `base_url` field
  before anything calls them guesses at the server surface and at what the
  cache needs from it; the guesses would then have to be argued against when
  the first real caller appears.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-10 — `Client` gains request and response hooks

- **Decision:** `Client` declares two async methods:
  `process_request(request)` for a request before it reaches the inference
  server, and `process_response(response)` for the server's reply before it
  reaches the caller. Both take and return `Any`, and neither says what it
  does to the object.
- **Rationale:** these are the two points where the cache can act — before the
  server sees a prompt, and before the caller sees the reply — and no more
  than that is known yet. `Any` keeps the transport and payload types open:
  naming a request class or a header set now would pick a protocol before
  there is a caller to need it.
- **Status:** signatures only; `GenericClient` is unchanged. `make check` and
  `ruff format --check` pass.

## 2026-12-10 — `Client.process` is the one method for now

- **Decision:** `Client` carries a single method,
  `async process(prompt: str) -> str` — the prompt goes in, the reply comes
  back. `GenericClient` still declares nothing of its own.
- **Rationale:** the cache only needs one call into the server to exist at
  this point; everything else about the client is still guesswork. `str` in
  and `str` out is the narrowest signature that types as a prompt and a
  reply — streaming, sampling options, and token-level access are not
  expressed until something asks for them.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-10 — `process` returns the processed prompt

- **Decision:** `Client.process(prompt: str) -> str` takes the incoming
  prompt and returns the processed prompt. Supersedes the reply-from-server
  reading in the entry above.
- **Rationale:** the method is a transform on the prompt, not a round trip to
  the server; the string type stays on both sides because the prompt is text
  going in and text coming out.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-10 — No comments in host code

- **Decision:** `AGENTS.md` gains a no-comments rule: host code carries no
  `#` commentary, section banners, or TODOs unless asked, with `# noqa`,
  `# type: ignore`, and shebangs as the only exceptions; docstrings stay.
  Comments already inside `built-in-plugins/` are left in place. `.gitignore`
  lost its three section headers, and the trailing prose on the lone `noqa`
  in `engine.py` was trimmed to the directive itself.
- **Rationale:** a comment states what the code said at one moment and then
  drifts; the moved plugin's banners and inline notes are a case in point,
  which is why they are being kept only where the user asked for them.
  Docstrings are part of the API, not commentary.
- **Status:** `make check` and `ruff format --check` pass. The only comment
  left in `src/` is the directive on `Engine`, which ruff needs to suppress
  `B024` while the class has no abstract methods.

## 2026-12-10 — Docstrings stripped from the host package

- **Decision:** every docstring in `src/llama_prefix_cache/` is gone — module,
  class, and method — replaced by `...` where the docstring was the whole
  body. `AGENTS.md` now reads "no comments or docstrings". Supersedes the
  "docstrings stay" clause in the entry above; `built-in-plugins/` is still
  untouched and keeps its docstrings and comments.
- **Rationale:** the long `Store` and `RungStore` docstrings had already
  drifted from the code behind them — they described a rung-off mode and a
  prefix-addressable `save`/`restore` that the moved plugin does not
  implement. Prose that restates a signature is a second copy of the
  interface, and the one that wins is always the signature.
- **Status:** `make check` and `ruff format --check` pass after reformatting;
  `src/` now holds no docstring text at all. The decisions those docstrings
  encoded remain in the `log.md` entries of 2026-12-10.

## 2026-12-10 — What the docstrings said that nothing else does

- **Decision:** the docstring-stripping entry supersedes the "signatures and
  docstrings only" and "docstring only" Status lines in the Store-seam, rung-
  support, mode-guard, and Engine entries. Two contract statements that lived
  only in the `Store` docstring are recorded here: a store never reads or
  writes outside its `path`, and the caller may delete `source` once `save`
  returns. `restore` returning `int | None` means the count of leading tokens
  the written state covers, or `None` when no stored state is a prefix, with
  `dest` left untouched on `None`.
- **Rationale:** `log.md` is git-ignored, so a decision recorded only here
  survives on one machine; recording them is still better than leaving the
  reader to infer `int | None` from a name. `.mypy_cache/` was added to
  `.gitignore`, which had been covering it only through the `.gitignore` mypy
  writes inside it.
- **Status:** `make check` and `ruff format --check` pass. Undecided: `Engine`
  keeps the repo's only `# noqa: B024`; dropping `ABC` or making it a
  `Protocol` would remove the directive by changing the class, not the
  comment policy.

## 2026-12-10 — `clients/` is the second plugin kind; open-code is the first

- **Decision:** `built-in-plugins/clients/open-code/` is a distribution with its
  own `pyproject.toml`, entry point `open-code` under
  `llama_prefix_cache.clients`, and the import package `open_code` holding
  `OpenCodeClient(Client)`. Hyphen for the distribution name, underscore for
  the import package, as with the host itself.
- **Rationale:** the folder groups by extension point, so a client plugin is a
  peer of a store plugin, not a subdirectory of one; the entry-point group per
  kind keeps discovery from having to guess what a plugin is. `OpenCodeClient`
  declares nothing yet — it inherits `Client.process`, and the host has no
  loader to exercise it.
- **Status:** scaffold only, no bodies; `make check` and
  `ruff format --check` pass. The plugin is not a uv workspace member yet, so
  it is not installed, imported, or linted by the host; `built-in-plugins/` is
  excluded from ruff by design.

## 2026-12-10 — Drop-in plugin directory resolves through XDG

- **Decision:** `src/llama_prefix_cache/plugins.py` holds `plugin_dir()`:
  `LLAMA_PREFIX_CACHE_PLUGINS` wins if set; else
  `$XDG_DATA_HOME/llama-prefix-cache/plugins` when that variable is absolute;
  else `~/.local/share/llama-prefix-cache/plugins`. Config will live under
  `$XDG_CONFIG_HOME/llama-prefix-cache/`, not in the plugin directory. The
  function is resolved at call time, not at import.
- **Rationale:** the host supports both installed plugins (entry points) and
  copied-in ones, so the copied-in path needs a stable home. XDG keeps data
  and config separate from the start instead of moving them later. The env
  override lets a user point the directory anywhere without editing config;
  the absolute-path check follows the XDG rule that a relative `XDG_DATA_HOME`
  is ignored. No `platformdirs` dependency, so the host stays pure Python.
- **Status:** function only; nothing creates the directory and no loader reads
  it yet. `make check` and `ruff format --check` pass.

## 2026-12-10 — `pyproject.toml` is the plugin manifest, with an `api` field

- **Decision:** a plugin is described entirely by its own `pyproject.toml` —
  `[project] name` is the plugin name, `[project.entry-points]` gives the kind
  and the `module:Class` target, and a `[tool.llama-prefix-cache] api = 1`
  table states the host protocol version. No separate `plugin.toml`. Installed
  plugins are read through `importlib.metadata`; copied-in ones are parsed
  with `tomllib`. `open-code` has the table.
- **Rationale:** one file describes the plugin whether it was installed or
  copied; adding a second manifest would mean two places to keep in step and
  two names for the same plugin. The group name already encodes the kind.
  `pyproject.toml` has no native field for "protocol version", so the tool
  table supplies it, and the host can reject a plugin whose `api` it does not
  speak instead of failing at the first `save`.
- **Status:** the table exists on `open-code` only; nothing reads it yet.
  `make check` and `ruff format --check` pass.

## 2026-12-10 — One loader, two routes, `api` enforced on drop-ins

- **Decision:** `src/llama_prefix_cache/loader.py` exposes `discover()` and
  `load(name)`. `discover()` merges entry points from both groups with the
  folders under `plugin_dir()`. A drop-in folder must have a parseable
  `pyproject.toml`, exactly one `llama_prefix_cache.*` entry-point group with
  exactly one target, `[tool.llama-prefix-cache] api == API`, and a target
  that is a class subclassing `Store` or `Client`. Any failure skips that
  folder with a `UserWarning` naming it; the rest still load. An installed
  plugin wins over a dropped-in folder of the same name, and the shadowed copy
  is skipped with a warning. Drop-in imports put `<folder>/src` (else the
  folder) on `sys.path`.
- **Rationale:** both routes read the same `pyproject.toml`, so kind and target
  cannot disagree between them. Skipping rather than aborting matches the
  drop-in workflow, where users will copy junk and half-finished folders.
  Installed-wins keeps the managed copy authoritative and makes the collision
  visible instead of silently changing which code runs.
- **Status:** `Client` gained `@runtime_checkable` so the post-load
  `issubclass` check can run against a protocol. The `api` check covers
  drop-ins only — a built wheel's metadata carries no tool table, so an
  installed plugin is trusted by version instead. `requires-python` moved from
  3.10 to 3.11, and ruff/ty targets with it, because `tomllib` is 3.11+.
  `make check` and `ruff format --check` pass; both routes verified by hand
  (drop-in copy in `/tmp`, then `uv pip install` and uninstall of `open-code`),
  including the bad-`api` and missing-target cases.

## 2026-12-10 — Drop-in directory removed; entry points only

- **Decision:** the loader reads entry points only. `plugins.py`,
  `plugin_dir()`, `LLAMA_PREFIX_CACHE_PLUGINS`, the `tomllib` manifest parse,
  the `sys.path` insert, the `api` check, and `[tool.llama-prefix-cache]` in
  `open-code` are gone. `discover()` iterates the two groups and `_check`s each
  loaded target; a bad plugin is skipped with a warning. Supersedes the
  XDG-plugin-dir and "two routes" entries above; `requires-python` and the
  ruff/ty targets are back to 3.10 and `uv.lock` is unchanged.
- **Rationale:** a directory of importable source folders is not a standard
  plugin mechanism; it shares `sys.path` across plugins, cannot ship compiled
  or third-party dependencies (`qwen4_store` needs both), and has no version
  metadata to check. Entry points are what the installed half already used and
  what the ecosystem expects.
- **Status:** `make check` and `ruff format --check` pass. Verified installed →
  `discover()` finds `open-code`; uninstalled → `{}` and `load` raises
  `LookupError`. `Client` keeps `@runtime_checkable` so `_check` can
  `issubclass` it. Nothing committed; `plugins.py` shows as deleted against
  `HEAD` until it is.

## 2026-12-11 — App, Config, and interceptor removal

- **Decision:** `cli.py` parses into a frozen `Config` (`upstream`, `host`,
  `port`, `stores`, `clients`, `path`) and calls `App.build(config).run()`.
  `App` holds `stores: dict[str, Store]` and `clients: dict[str, Client]`,
  keyed by entry-point name, plus `engine` and `proxy`. `build` loads each
  name, constructs stores with `config.path` (raising `ValueError` if a store
  is requested without `--path`), and builds the proxy. `interceptor.py` is
  deleted; the seams were never implemented and the proxy has no use for them.
- **Rationale:** the entry point should parse and hand off, not wire; plugin
  objects are addressed by name so a dict is the honest container. No
  `NullStore`/`GenericClient` passthroughs were added — an empty dict already
  means "no store configured".
- **Status:** `make check` and `ruff format --check` pass. `LlamaEngine()`
  still takes no arguments, so the loop cannot reach the stores/clients yet;
  `App.run` still raises `NotImplementedError`.

## 2026-12-11 — Interceptor module restored

- **Decision:** `interceptor.py` (`IncomingInterceptor`, `OutgoingInterceptor`)
  is back, restored verbatim from `d6b2460`, and the README layout lists it
  again. Supersedes the "interceptor removal" entry above.
- **Rationale:** the seams are wanted after all; keeping the file costs two
  empty classes and the proxy still ignores them.
- **Status:** `make check` and `ruff format --check` pass. Nothing imports the
  classes yet.

## 2026-12-11 — Interceptor seam and one-way dependencies

- **Decision:** `interceptor.py` holds `Interceptor(stores, clients, engine,
  forward)`. `Proxy` no longer registers its own method: `Proxy.forward` keeps
  the streaming code and `Proxy.run(handle)` registers the injected callable
  (`Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]` in
  `proxy.py`). `App.build` constructs the interceptor with `proxy.forward`;
  `App.run` calls `proxy.run(interceptor.handle)`. `Interceptor.handle` is
  currently a pass-through to `forward`.
- **Rationale:** the name `Pipeline` was rejected — nothing threads through
  stages, it is an ordered decision (client chain, then first store hit).
  Dependency arrows stay one-way (`app -> interceptor -> {store, client,
  engine}`, `app -> proxy`, `proxy -> aiohttp only`), so no import cycle and no
  Protocol workaround; the seam is the plain callable aiohttp itself expects.
- **Status:** `make check` and `ruff format --check` pass; `serve --port 8099`
  returns 200 through `Interceptor.handle`. Undecided: session ownership
  (per-request in `Proxy.forward` today, would move to `App` for reuse) and
  whether the store walk lives here or in the engine.

## 2026-12-11 — Review fixes: Handler module, rung flag, discovery cache

- **Decision:** `Handler` moved out of `proxy.py` into a neutral `handler.py`,
  so `interceptor.py` no longer imports upward and the arrows stay `app ->
  {interceptor, proxy}` with both pointing down. `RungStore.__init__` now
  actually records `self.rung_enabled`. `discover()` is `@cache`d, so
  `App.build` scans entry points once instead of once per plugin name.
  `Config.stores`/`clients` are tuples. `loader.py` uses relative imports and
  the README layout lists `store.py`, `client.py`, `loader.py`; the
  `interceptor.py` line no longer says "pipeline".
- **Rationale:** these came from the standing reviewer. The import edge was a
  real layering violation, the unrecorded `rung_enabled` made the stub lie
  about its constructor, and per-name discovery repeated work at startup.
- **Status:** `make check` and `ruff format --check` pass; `serve --port 8099`
  returns 200 through `Interceptor.handle`; with `open-code` installed the
  build produces `clients={'open-code': ...}` and `interceptor.forward is
  proxy.forward`. Trade-off accepted: cached discovery means a plugin
  installed while the process runs is not picked up until restart.

## 2026-12-11 — Transport is no longer the top of the call stack

- **Decision:** `Proxy` is a pure transport helper now: `Proxy(upstream)` and
  `forward(request, body)`; its `run` is gone and `handler.py` is deleted.
  `Interceptor(stores, clients, engine, proxy)` owns `handle(request)`, reads
  `await request.read()` itself, and calls `proxy.forward(request, body)`.
  `App` holds `host`/`port` and starts the server directly with
  `web.run_app` routed to `interceptor.handle`. Arrows are now `app ->
  interceptor -> proxy -> aiohttp`, with no back-edge.
- **Rationale:** the previous wiring had `proxy.run(interceptor.handle)` while
  the interceptor called `proxy.forward`, i.e. a call loop even though the
  imports were acyclic; and `forward` read the body itself, so a rewritten
  prompt had no way in. Moving the read up one layer gives the interceptor the
  bytes it must rewrite.
- **Status:** `make check` and `ruff format --check` pass; `serve --port 8099`
  returns 200 for `GET /v1/models` and `POST /completion` through the
  interceptor. Known remaining smell: `forward` opens a `ClientSession` per
  request; hoisting it to `App` is independent of this change.

## 2026-12-11 — App keeps only what run reads

- **Decision:** `App` fields are `interceptor`, `host`, `port`. `stores`,
  `clients`, `engine`, and `proxy` are locals in `build` that go straight into
  `Interceptor(stores, clients, LlamaEngine(), Proxy(upstream))`. Tests that
  need them reach `app.interceptor.*`.
- **Rationale:** those four were constructor arguments kept as duplicated
  references that `run` never read; the same object graph now exists once.
- **Status:** `make check` and `ruff format --check` pass; `vars(App)` is
  `['host', 'interceptor', 'port']` and `serve --port 8099` still returns 200.

## 2026-12-11 — Server startup back in proxy.py

- **Decision:** `proxy.py` gained module-level `serve(handle, host, port)`
  holding the `web.Application`/route/`run_app` code and a local `Handler`
  alias; `App.run` is now one line: `serve(self.interceptor.handle,
  self.host, self.port)`. `app.py` no longer imports `aiohttp`.
- **Rationale:** starting an HTTP server is transport work, not composition;
  `App` should only hand the interceptor to the thing that serves it. A
  function rather than `Proxy.run` keeps `Proxy` stateless and avoids the
  earlier object-level back-edge.
- **Status:** `make check` and `ruff format --check` pass; `serve --port 8099`
  returns 200.

## 2026-12-11 — Redesign pass over the wiring

- **Decision:** `Config` moved to a neutral `config.py`; `proxy.py` is now two
  functions (`forward(upstream, request, body)`, `serve(handle, host, port)`)
  plus `Handler`, with no `Proxy` object; `Interceptor` holds `upstream` and
  the plugins; `App(config)` is constructed via `App.build` and only holds
  `interceptor`, `host`, `port`; `loader.discover(kind)` / `load(kind, name)`
  are kind-aware over `{"clients", "stores"}`.
- **Rationale:** `Proxy` existed only to hold one string, so a class bought
  nothing; `Config` living in `app.py` made the CLI shape part of the
  composition root; and the single merged plugin namespace let a store and a
  client with the same name shadow each other, which `load(kind, name)` now
  cannot. Arrow shape stays one-way: `cli -> app -> interceptor -> proxy`.
  Supersedes the 2026-12-11 `App` field-trimming and `serve` entries.
- **Status:** `make check` and `ruff format --check` pass. Build with
  `open-code` gives `App(stores={}, clients={'open-code'}, ...)` and
  `interceptor` holds `upstream`, `stores`, `clients`, `engine`. Guards:
  store without `--path` → `ValueError`, unknown name → `LookupError: unknown
  clients plugin 'nope'`. `serve --port 8099` returns 200.

## 2026-12-12 — Supervisor loop in `App.run`

- **Decision:** `App.run` is now `asyncio.run(self._run())`; `_run` starts
  `proxy.serve()` and `engine.serve()` as tasks and supervises them with an
  explicit `asyncio.wait(..., FIRST_COMPLETED)` loop plus `try/finally`
  cancellation instead of `asyncio.TaskGroup`. `Proxy.run` became
  `async serve()` (`AppRunner` + `TCPSite`, no `web.run_app`). `Engine` gained
  an abstract `serve()`; `App.build` creates the `asyncio.Queue` and passes it
  to `LlamaEngine`, which currently just consumes from it.
- **Rationale:** `TaskGroup` hides the shutdown policy; the explicit loop makes
  the one decision ("any task finishes → stop everything") visible and leaves
  room for restart/logging later. `web.run_app` would start its own loop, so
  the proxy had to stop owning one. The queue is the agreed proxy→engine
  channel; `App` owns it because it is the composition root.
- **Status:** `make check` and `ruff format --check` pass; `serve --port 8095`
  answers `/v1/models` with 200 and exits 0 on SIGINT. Engine request handling
  is still a placeholder (`await inbox.get()` with no producer).

## 2026-12-12 — Engine owns the inbox

- **Decision:** `LlamaEngine()` creates its own `asyncio.Queue` in `__init__`
  and exposes it as `engine.inbox`; `App` no longer holds or creates the queue.
  Wiring the proxy is still `App`'s job (`Proxy(..., engine.inbox)` once the
  request path exists).
- **Rationale:** the queue is the engine's input port, not shared app state;
  keeping it on the engine means `App` does not need to know the messaging
  detail. Supersedes the "App owns the inbox" point in the 2026-12-12
  supervisor-loop entry.
- **Status:** `make check`, format check, and the SIGINT smoke test pass.

## 2026-12-12 — Inbox moved onto `Engine`

- **Decision:** `Engine.__init__(inbox)` now assigns `self.inbox`; `LlamaEngine`
  no longer defines `__init__`. Supersedes the placement in the entry above.
- **Rationale:** every engine needs an input, so the queue is part of the base
  contract rather than an accident of `LlamaEngine`.
- **Status:** `make check` and `ruff format --check` pass; proxy still returns
  200 and SIGINT exits 0.

## 2026-12-12 — `Engine.serve` renamed to `Engine.start`

- **Decision:** the abstract entry point is `Engine.start()`; `LlamaEngine.start`
  implements it. Supersedes the method name in the two entries above.
- **Rationale:** `start` matches the long-lived lifecycle method the knowledge
  notes and `TaskGroup`-style supervision refer to; `serve` was a leftover from
  `Proxy.run`.
- **Status:** `make check` and `ruff format --check` pass; proxy returns 200 and
  SIGINT exits 0.

## 2026-12-12 — Supervisor loop replaced by `TaskGroup`; Python floor 3.11

- **Decision:** `App._run` is now `async with asyncio.TaskGroup() as tg:` with
  `proxy.serve()` and `engine.start()`; the explicit `create_task` +
  `asyncio.wait(FIRST_COMPLETED)` loop and its `try/finally` are gone.
  `requires-python`, `tool.ty.environment.python-version` and the ruff
  `target-version` move from 3.10 to 3.11; README and the open-code plugin
  `requires-python` follow. Supersedes the supervisor-loop entry above.
- **Rationale:** with two immortal tasks the explicit loop could only ever run
  once, and "run code between yields" is not something any `while` in `_run`
  can do — that is the event loop's job (a `Task._step` wrapper via
  `loop.set_task_factory` if ever needed). The user chose the smaller policy:
  any task ending cancels the rest. `TaskGroup` needs 3.11, and 3.10 is EOL,
  so the floor moved rather than keeping a 3.10-only loop.
- **Status:** `make check` and `ruff format --check` pass; `/v1/models` returns
  200 and SIGINT exits 0. Crash path now surfaces as `ExceptionGroup`.

## 2026-12-12 — `App._background` stub task

- **Decision:** `_run` starts a third task, `self._background()`, alongside
  `proxy.serve()` and `engine.start()`. The stub body is
  `await asyncio.Event().wait()` — it parks forever and does nothing.
- **Rationale:** a placeholder for periodic/auxiliary work the app may add
  later, in the simplest form that cannot affect the other two tasks. Parking
  rather than returning matters: a returning task would end the `TaskGroup`
  and shut the app down. Rejected the per-yield scheduler hook
  (`Task._step` + `loop.set_task_factory`) as too invasive for the need.
- **Status:** `make check` and `ruff format --check` pass; `/v1/models` returns
  200 and SIGINT exits 0. No behaviour added yet.

## 2026-12-12 — `Interceptor` task

- **Decision:** new module `src/llama_prefix_cache/interceptor.py` with class
  `Interceptor` and `async def start() -> None`. `App` builds one in `build()`
  and `_run` starts it as a fourth `TaskGroup` task.
- **Rationale:** gives the proxy→engine hop an explicit place to sit later. The
  body parks (`await asyncio.Event().wait()`) like `_background`, so wiring it
  up now cannot shut the app down; a bare `...` body would return immediately
  and cancel the other tasks.
- **Status:** `make check` and `ruff format --check` pass; `/v1/models` returns
  200 and SIGINT exits 0. No behaviour yet.

## 2026-12-12 — Request pipeline: proxy → interceptor → engine

- **Decision:** two queues instead of one. `App.build` creates `proxy_queue`
  (proxy → interceptor) and `inbox` (interceptor → engine); each queue has
  exactly one consumer, so no arbitration or race. `Proxy.handle` wraps the
  request in `Message`, puts it on `proxy_queue`, waits on `message.done`, and
  returns a placeholder `web.Response()`. `Interceptor.start` reads the body
  (`request.json()`, only when `can_read_body`), sets `message.prompt` from
  `body["prompt"]`, and forwards the same object to `inbox`. `LlamaEngine`
  consumes from `inbox` and resolves `done` (placeholder).
- **Rationale:** the reply path is a per-message `asyncio.Future` created by
  the proxy; whoever finishes sets the result and the awaiting handler resumes.
  No second reply queue. The proxy hands the raw `web.Request` over and the
  interceptor owns body parsing, so the engine never touches aiohttp request
  objects. The proxy's old inline upstream passthrough was deleted; forwarding
  moves into the engine once the response channel is decided.
- **Status:** `make check` and `ruff format --check` pass. GET `/v1/models`
  returns 200 and POST `/v1/completions` with a JSON body returns 200 (empty);
  SIGINT exits 0. Open: how the response/stream gets back to `handle`, whether
  non-generation requests enter the pipeline at all, and signal upstream when
  the client disconnects.

## 2026-12-12 — Split message types per queue

- **Decision:** `message.py` now holds two dataclasses instead of one:
  `RequestMessage(request, done)` for `proxy_queue` and
  `EngineMessage(done, prompt)` for `inbox`. The interceptor converts one into
  the other, carrying the same `done` future so the handler still resolves.
- **Rationale:** each queue gets the type it actually needs — the proxy-side
  message holds the raw `web.Request` and has no `prompt`; the engine-side
  message holds the prompt and has no request object, which keeps aiohttp out
  of the engine by construction rather than by convention.
- **Status:** `make check` and `ruff format --check` pass; GET `/v1/models` 200,
  POST with JSON body 200, SIGINT exits 0.

## 2026-12-13 — Slot save/restore wired in `LlamaBackend`

- **Decision:** `LlamaBackend.save(id)` and `restore(id)` each POST
  `{upstream}/slots/{id}` with `action=save|restore` and
  `filename=slot-{id}.bin`, then `raise_for_status()`. No shared helper — the
  two bodies are written out in full.
- **Rationale:** the backend only knows the slot id, and the file is assumed to
  already live in llama-server's `--slot-save-path` (flat names only, so the
  store directory cannot be addressed directly). Deriving the filename from the
  slot id keeps the two calls symmetric — save and restore always agree on the
  same file — with no extra parameter or lookup.
- **Status:** `make check` and `ruff format --check` pass. Against a stub,
  save/restore produced `POST /slots/0?action=save|restore&filename=slot-0.bin`.
  Not wired yet: the `Store` handoff and the token prefix used as the store key.

## 2026-12-13 — Interceptor PoC: save after a request, restore on repeat

- **Decision:** `Interceptor` keeps a `set[str]` of prompts it has saved and
  targets slot `0`. On a known prompt it `await`s `backend.restore(0)` before
  resolving the future; on an unknown one it schedules `save_later(prompt)`,
  which sleeps 0.5 s and calls `backend.save(0)`, then adds the prompt to the
  set. Failures on either call are swallowed (restore drops the prompt from the
  set, save just returns) so a missing file or dead server can never take the
  app down.
- **Rationale:** proof of concept only — whole-prompt string equality stands in
  for real prefix matching (no tokenizer yet), and `-np 1` makes slot 0 the only
  slot, so save/restore always agree. The 0.5 s delay lets the forwarded
  completion reach the server first; llama-server then defers the save until
  the slot is idle, so the file lands with post-generation state.
- **Status:** verified against `llama-server` (llama-qwen4 build, LFM2.5-350M,
  `-c 1024 -np 1 --slot-save-path /tmp/opencode/slots`). First request
  evaluated 611 prompt tokens in 392 ms and wrote `slot-0.bin` (7.7 MB); after
  killing and restarting the server, the repeat request restored the file
  (`restored 2 context checkpoint(s)`) and evaluated 4 tokens in 13 ms. A new
  prompt restored nothing (605 tokens, 335 ms). Deleting the file and replaying
  a "known" prompt logged a restore error but still returned 200 and re-saved.
- **Note:** this llama-server fork takes `filename` in the JSON body of
  `POST /slots/{id}?action=save|restore`, not as a query parameter as the stock
  tree does. `LlamaBackend.save`/`restore` send it in the body (query carries
  `action` only) and would need both forms to run against stock upstream.

## 2026-12-13 — Config file: XDG path, flat keys, CLI wins

- **Decision:** settings load from `$XDG_CONFIG_HOME/llama-prefix-cache/config.toml`
  (falling back to `~/.config/...`), overridable with `--config`. The file is flat
  TOML mirroring the `serve` flags: `upstream`, `host`, `port`, `path`,
  `store_plugins`, `client_plugins`. Precedence is flag > file > default, using
  `default=None` in argparse so "not given" is distinguishable. `~` in `path` is
  expanded. Unknown keys raise. Parsing uses stdlib `tomllib`; no new dependency.
  Merge moved out of `cli.py` into `config.py`, which now owns `Config` too, so the
  CLI stays a pure entry point.
- **Rationale:** the tool is installed with `uv tool install` and run from any
  directory, so a repo-local file would follow the checkout instead of the user.
  Flat keys because `serve` is the only command with options; tables can arrive if
  the other commands grow flags. Renamed `stores`/`clients` to `store_plugins`/
  `client_plugins` in the file, the dataclass, and the flags (`--store-plugin`,
  `--client-plugin`) so the three names cannot drift apart.
- **Status:** `make check` and `ruff format --check` pass. Verified: missing file
  gives defaults; the XDG path is picked up; file values load; `path` expands;
  CLI values override file values; an unknown key reports
  `/path: unknown keys: upsteam`. `store_plugins`, `client_plugins`, and `path`
  still do nothing until the store wiring returns.

## 2026-12-13 — Slot index: minimal `db.py`

- **Decision:** `db.py` holds one table, `slots(id TEXT PRIMARY KEY, path TEXT NOT NULL)`,
  and a `Db(path)` class with three methods — `get(id) -> str | None`, `put(id, path)`
  (upsert through `ON CONFLICT(id) DO UPDATE`), `delete(id)`. `path` is the flat
  filename used in `POST /slots/{id}?filename=...`, not an absolute path. Schema is
  created on connect with `CREATE TABLE IF NOT EXISTS`; no migrations, no timestamps,
  no size column.
- **Rationale:** start with the smallest table that can answer "which saved file goes
  with this id" and grow columns only when a caller needs them. Timestamps and LRU
  can be added later without changing the two-column shape.
- **Status:** not wired into `App` or the store; standalone. `make check` and
  `ruff format --check` pass. Verified against `/tmp/opencode/slots.db`: miss gives
  `None`, `put`/`get` round-trips, second `put` on the same id replaces the path,
  `delete` removes one row and leaves the rest.

## 2026-12-15 — Slot index: text-prefix table replaces `slots(id, path)`

- **Decision:** `db.py` now stores `prefixes(prefix TEXT PRIMARY KEY, id TEXT NOT NULL)`.
  `put(prefix, id)` upserts, `delete(prefix)` removes, and `find(text)` returns the id of
  the longest stored prefix that is a prefix of `text` (`None` on miss). The db does not
  interpret `id`; it is whatever the caller uses to name a save file. The whole prompt
  text is stored, so any match length is found without pre-cutting it on save.
- **Rationale:** lookup is one indexed backward range scan: any prefix of `text` sorts
  `<= text`, and the longest prefix is lexicographically the largest. `substr` verifies
  each candidate without `LIKE` wildcard escaping, ordered by `prefix DESC`, so the
  first match is the longest.
- **Status:** standalone, not wired. `make check` and `ruff format --check` pass.
  Verified round-trips, longest-match ordering, miss on non-prefix, upsert replacing id,
  and delete.

## 2026-12-15 — Db owned by `App.build`, passed to `Interceptor`

- **Decision:** `db.py` gains `default_path()` resolving
  `$XDG_STATE_HOME/llama-prefix-cache/cache.db`, falling back to
  `~/.local/state/llama-prefix-cache/cache.db`. `App.build` creates the parent
  directory, opens one `Db`, and passes it as the fourth `Interceptor` argument
  (`Interceptor.db`). No lookup or save is wired yet.
- **Rationale:** the db file is runtime state, not config or store data, so it
  lives under XDG state; the composition root owns the instance like `Store`.
- **Status:** `make check` and `ruff format --check` pass. Verified with
  `XDG_STATE_HOME=/tmp/opencode/xdg-state`: `App.build` creates the directory
  and `cache.db` and `app.interceptor.db` is connected.

## 2026-12-15 — Db path resolution moved out of `db.py`

- **Decision:** `default_path()` left `db.py`; `app.py` owns `db_path()` with the
  same `$XDG_STATE_HOME` fallback and passes the resolved path to `Db`. `db.py`
  now only opens the file and queries the table.
- **Rationale:** `db.py` is storage only; resolving where the state lives is
  composition-root work, like loading the config file in `config.py`.
- **Status:** `make check` and `ruff format --check` pass; temp-prefix db creation
  re-verified.

## 2026-12-15 — Db path moved into `Config`

- **Decision:** `Config` gains `db: Path`. `config.py` resolves it from the `db`
  key in `config.toml`, the new serve flag `--db`, or `default_db_path()`
  (`$XDG_STATE_HOME/llama-prefix-cache/cache.db`, fallback
  `~/.local/state/llama-prefix-cache/cache.db`), with `~` expanded. `App.build`
  only reads `config.db` and creates its parent. Supersedes the `app.py db_path()`
  entry above.
- **Rationale:** the CLI/config layer owns all resolution; `App.build` receives
  a complete `Config` and does no path or environment logic.
- **Status:** `make check` and `ruff format --check` pass. Verified XDG default,
  config-file value with `~`, CLI flag override, and `App.build` creating the
  configured db.

## 2026-12-15 — JSON `meta` column and `SlotMeta` serde

- **Decision:** `prefixes` gains `meta TEXT NOT NULL CHECK (json_valid(meta))`.
  `SlotMeta` is a frozen dataclass with `sha256`, `size`, `tokens`, `n_ctx`,
  `fingerprint`, and `media` (default empty), with `to_json`/`from_json`.
  `Db.put(prefix, id, meta)` stores serialized metadata and `Db.find(text)` returns
  `(id, SlotMeta) | None`.
- **Rationale:** keep slot compatibility and token-integrity metadata in one
  validated JSON column, mapped to a typed Python structure at the db boundary.
- **Status:** `make check` and `ruff format --check` pass. Verified JSON round-trip,
  default media handling, lookup returning id+meta, upsert replacing both, and miss.

## 2026-12-15 — Strict `SlotMeta` JSON validation

- **Decision:** `SlotMeta.from_json` rejects non-object JSON, missing or unknown
  fields, wrong scalar types, booleans used as integers, non-integer token entries,
  and non-string media entries. Existing two-column `prefixes` databases are not
  migrated; they must be removed/recreated or migrated separately.
- **Rationale:** `json_valid` only proves SQLite received parseable JSON, not that
  the payload matches the compatibility metadata contract.
- **Status:** `make check` and `ruff format --check` pass. Verified round-trip and
  rejection cases; existing-db migration remains open.

## 2026-12-15 — Flat compatibility fields in `SlotMeta`

- **Decision:** `SlotMeta` replaces the opaque `fingerprint` field with flat
  compatibility fields: `model_sha256`, `kv_cache_type_k/v`, `flash_attn`,
  `rope_freq_base/scale`, `rope_scaling_type`, `yarn_ext_factor/attn_factor/
  beta_fast/beta_slow`, `yarn_orig_ctx`, `swa_full`, `kv_unified`, `n_parallel`,
  `build_info`, `state_seq_version`, `server_tokens_version`,
  `chat_template_sha256`, plus optional `mmproj_sha256`, `lora_sha256`,
  `lora_scales`, `draft_model_sha256`, `slot_ckpt_version`,
  `slot_draft_version`, `mtmd_version`, and `media`. Supersedes the
  `SlotMeta` field list in the entries above; the schema, serde methods, and
  `Db` method signatures are unchanged.
- **Rationale:** keep each compatibility input visible and versionable instead of
  collapsing it into one opaque fingerprint.
- **Status:** `make check` and `ruff format --check` pass. Verified full optional
  JSON round-trip, default-filled optional fields, type-rejection cases, lookup,
  upsert, and miss. Existing-db migration remains open.

## 2026-12-16 — Drop `tokens` from `SlotMeta`

- **Decision:** Remove the `tokens` field from `SlotMeta` and its serde checks;
  token identity storage is deferred for a later decision. Supersedes the
  `tokens` field in the earlier `SlotMeta` entries.
- **Rationale:** defer token metadata handling until after the remaining
  metadata and store wiring work.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Plugin identity and nested plugin data in `SlotMeta`

- **Decision:** Add required `plugin: str` naming the plugin that saved the slot,
  and optional `plugin_data: dict[str, object]` (default empty) for plugin-owned
  nested JSON. `SlotMeta.from_json` requires `plugin_data` to be a JSON object
  when present.
- **Rationale:** record slot ownership and leave room for plugin-specific
  metadata without flattening or constraining it yet.
- **Status:** `make check` and `ruff format --check` pass. Verified nested-object
  round-trip, default-empty `plugin_data`, and rejection of non-object data.

## 2026-12-16 — Interceptor no longer pre-reads request JSON

- **Decision:** Remove the body-reading/JSON-validation block from
  `Interceptor.start`; it only resolves the proxy message with the request.
- **Rationale:** request body handling is deferred.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Interceptor extracts request prompt

- **Decision:** `Interceptor.handle` resolves the proxy message after reading the
  JSON body (when present) and returns `body.get("prompt")` as `str | None`.
- **Rationale:** begin pulling prompt data in the interceptor for later lookup.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Proxy intercepts only chat-completions paths

- **Decision:** `LlamaProxy.handle` sends only `/v1/chat/completions` and
  `/chat/completions` through the sink/interceptor; all other paths go straight
  to `backend.handle`.
- **Rationale:** focus interception on the client chat endpoints.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Interceptor chat-completions sub-handler

- **Decision:** add `Interceptor.handle_chat_completions` stub for the two
  chat-completions paths; body intentionally unimplemented.
- **Rationale:** reserve a dedicated sub-handler before deciding its logic.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Interceptor handle routes chat-completions paths

- **Decision:** `Interceptor.handle` dispatches `/v1/chat/completions` and
  `/chat/completions` to `handle_chat_completions`; other paths keep the
  existing body-read/prompt path.
- **Rationale:** connect the dedicated sub-handler to its URLs.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Interceptor separates completions sub-handler

- **Decision:** move the existing body-read/prompt extraction out of
  `Interceptor.handle` into `handle_completions`; `handle` now only routes.
- **Rationale:** keep `handle` as a dispatcher with one sub-handler per URL group.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Move body/prompt extraction into chat sub-handler

- **Decision:** the body-read, `prompt` extraction, and `message.result`
  resolution code moves from `Interceptor.handle` into
  `handle_chat_completions`; `handle` only dispatches and returns `None`
  otherwise.
- **Rationale:** keep chat-completions-specific work in its handler.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Empty Interceptor base class, LlamaInterceptor implementation

- **Decision:** `Interceptor` is an empty base class; the existing logic moves
  to `LlamaInterceptor(Interceptor)`, which `App.build` constructs and
  `App.interceptor` is typed as.
- **Rationale:** match the `Proxy`/`LlamaProxy` and `Backend`/`LlamaBackend`
  layering.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — LlamaInterceptor takes LlamaBackend

- **Decision:** narrow `LlamaInterceptor.__init__` `backend` type from generic
  `Backend` to `LlamaBackend`.
- **Rationale:** this interceptor is specific to the llama backend.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — LlamaBackend.apply_template

- **Decision:** add `LlamaBackend.apply_template(body)` posting JSON to
  `{upstream}/apply-template` and returning `payload["prompt"]`.
- **Rationale:** expose the stock template rendering endpoint for chat requests.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Interceptor applies chat template

- **Decision:** `handle_chat_completions` calls
  `backend.apply_template(body)` and stores the result in `prompt`.
- **Rationale:** render the chat request through llama-server's template.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Pass explicit template fields to apply-template

- **Decision:** `handle_chat_completions` filters the chat body to explicit
  template-affecting fields before calling `backend.apply_template`.
- **Rationale:** avoid forwarding unrelated sampling/transport fields.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Response-stage interceptor message

- **Decision:** `ProxyMessage` is the parent of `ProxyRequestMessage` and
  `ProxyResponseMessage`. For `INTERCEPTED_PATHS`, `LlamaProxy.handle` sends a
  request message before `backend.handle` and a response message after it,
  awaiting `done` before returning. `LlamaInterceptor.handle` dispatches by
  message type; response messages go to `handle_chat_completions_response`.
- **Rationale:** give the interceptor a post-response hook without affecting
  other paths.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Concurrent interceptor handling

- **Decision:** `LlamaInterceptor.start` schedules one `asyncio.create_task`
  per message instead of awaiting `handle` serially. Tasks are tracked in
  `self.tasks`; the done callback discards the task and retrieves its exception.
- **Rationale:** a slow interceptor `handle` should not stall other intercepted
  requests. All work stays on the same event loop, so futures remain safe.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-16 — Concurrent interceptor message handling

- **Decision:** `LlamaInterceptor.start` runs each message in its own task
  inside an `asyncio.TaskGroup`.
- **Rationale:** one slow `handle` call no longer blocks other intercepted
  messages; task failures still fail fast.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-17 — Store token prefixes as BLOB

- **Decision:** store token lists in `prefixes.prefix` as fixed-width big-endian `BLOB`
  values instead of rendered text. `Db.find`, `put`, and `delete` take token id
  sequences and pack them with 4-byte big-endian integers while preserving the existing
  indexed longest-prefix query.
- **Rationale:** bytewise BLOB ordering matches token-sequence ordering, so the same
  SQLite index range query still finds the longest saved prefix. This makes the slot
  identity include generated tokens while keeping lookup in SQLite.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-17 — Force verbose upstream and strip unless requested

- **Decision:** for intercepted chat-completions requests, `LlamaBackend.handle` sets
  `verbose: true` in the forwarded JSON body and records whether the client requested it.
  Responses (JSON and SSE) have `__verbose` removed unless the client requested verbose.
- **Rationale:** keep verbose debug data available internally without leaking it to clients
  that did not ask for it.
- **Status:** `make check` passes; JSON and SSE stripping verified against a fake upstream.

## 2026-12-17 — Inject verbose flag in interceptor

- **Decision:** `ProxyRequestMessage` gains an optional `body: bytes | None`; for
  intercepted chat-completions requests `LlamaInterceptor.handle_chat_completions`
  writes `"verbose": true` into the JSON body and stores the encoded bytes on the
  message. `LlamaProxy.handle` passes that body on `LlamaBackendRequest.body`, and
  `LlamaBackend.handle` forwards it when set instead of re-reading the request.
- **Rationale:** the interceptor already parses the chat body, so the rewritten
  bytes can be handed directly to the backend. Supersedes the request-side placement
  and the response-stripping status in the previous entry; response stripping is not
  implemented yet.
- **Status:** `make check` passes; verified against a fake upstream that the forwarded
  chat body contains `"verbose": true`.

## 2026-12-18 — Custom result type for proxy request messages

- **Decision:** `ProxyRequestMessage.result` resolves to `ProxyRequestResult(body: bytes | None)`
  instead of `web.Request`. The original request stays with the proxy; the interceptor returns
  only the body bytes to forward (plus future result data as needed).
  `LlamaBackendRequest.body` carries it and `LlamaBackend.handle` forwards it when set.
  Supersedes the `ProxyRequestMessage.body` placement noted in the 2026-12-17 verbose entry.
- **Rationale:** `web.Request` is read-only and already held by the proxy, so it should not
  be the interceptor's result. The result type is the seam for modified request bytes.
- **Status:** `make check` passes.

## 2026-12-18 — Rename LlamaBackendRequest.body

- **Decision:** rename `LlamaBackendRequest.body` to `forwarded_body`.
- **Rationale:** it is the body bytes to forward upstream, distinct from the
  original `web.Request` body.
- **Status:** `make check` passes.

## 2026-12-18 — Rename backend request fields

- **Decision:** `LlamaBackendRequest.request` → `original_request`; `body` → `payload`
  (and `ProxyRequestResult.body` → `payload` for consistency).
- **Rationale:** keep the proxy's original `web.Request` distinct from the forwardable bytes.
- **Status:** `make check` passes.

## 2026-12-18 — Keep body field name

- **Decision:** keep `body` (not `payload`) on `LlamaBackendRequest` and
  `ProxyRequestResult`; only `request` → `original_request` remains from the rename.
- **Status:** `make check` passes.

## 2026-12-18 — Inject verbose flag in interceptor

- **Decision:** `handle_chat_completions` parses the request JSON, sets
  `verbose: true`, re-encodes it into `ProxyRequestResult.body`, and forwards that body.
- **Rationale:** force upstream verbose data for internal use; response stripping/pass-through
  is handled later.
- **Status:** `make check` passes.

## 2026-12-18 — Implement verbose response stripping

- **Decision:** `LlamaBackend.handle` no longer prepares or writes the client
  response; `LlamaBackendResponse` carries status, headers, a lazy content stream,
  and an idempotent `aclose()`. `LlamaProxy.handle` owns that response, runs the
  intercepted response hook, then writes the stream and closes it in `finally`.
  `ProxyRequestResult` and `ProxyResponseMessage` carry `verbose_requested` so the
  response hook knows the client's original verbose flag.
- **Stripping:** when `verbose_requested` is false, intercepted responses with
  media type `application/json` or `text/event-stream` get a lazy wrapper that
  observes `__verbose` before optionally deleting it. JSON bodies are buffered
  whole; SSE events are parsed one at a time with line-ending/framing preservation
  and multi-line `data:` joining. Malformed frames or other media types pass
  through byte-exact (fail open). Request and response hooks settle their futures
  on non-cancellation errors and do not let exceptions escape the TaskGroup.
- **Scope/tradeoffs:** upstream `Accept-Encoding`, compression, duplicate and
  hop-by-hop headers, BOM/invalid UTF-8, bodyless statuses, and shared future
  slot-saving observation are deliberately left alone and pass through on their
  existing behavior. Compressed or unparseable responses may leak `__verbose`;
  every intercepted `application/json` response pays full-body buffering/parsing
  to inspect the key. Concrete `LlamaBackendResponse`/`LlamaBackend` typing is
  propagated through `App`, `LlamaProxy`, and `message.py`, adding an explicit
  llama-backend dependency to the neutral message module since response messages
  are only used by the llama proxy/interceptor.
- **Status:** supersedes the earlier verbose-stripping and response-handling
  entries above; `make check` and `ruff format --check` pass; verified via the
  CLI against a fake upstream for JSON, multi-line SSE, verbose pass-through,
  non-intercepted `/v1/models`, and forced `verbose: true` requests.

## 2026-12-18 — Drop forced verbose and response stripping

- **Decision:** do not force `verbose: true` on chat-completions requests and
  remove the verbose stripping implementation introduced in the previous entry.
  Intercepted chat requests and responses now pass through unchanged; client
  `verbose: true` and server default verbose behavior are forwarded exactly as
  llama-server produces them. The unused `/apply-template` call was removed from
  `LlamaInterceptor` and `LlamaBackend.apply_template` was removed.
- **Rationale:** nothing currently consumes `__verbose`; slot saving is not
  implemented yet. For future slot saving, stock llama-server supports pinning
  `id_slot` in the request and returns `timings` (`prompt_n`, `cache_n`,
  `predicted_n`) and `usage` in normal OAI responses, including the final streamed
  chat chunk. Revisit forced verbose only if exact evaluated token ids from
  `__verbose.tokens` are proven necessary; if reintroduced, keep the stripping
  path small and aligned with llama-server's simple `data: <json>\n\n` SSE format.
- **Status:** supersedes the previous verbose-stripping entry; `make check` and
  `ruff format --check` pass; verified via CLI that requests/responses and
  client-requested verbose pass through byte-for-byte without hitting
  `/apply-template`.

## 2026-12-18 — Simplify verbose stripping inside backend stream

- **Decision:** supersede the previous "Implement verbose response stripping" entry.
  Revert the response-ownership rewrite and general SSE parser. `LlamaBackend.handle`
  keeps its existing prepared `web.StreamResponse` streaming flow and applies the
  transform inline: `ProxyRequestResult.strip_verbose` -> `LlamaBackendRequest.strip_verbose`
  drives JSON full-body or simple `\n\n`-framed SSE filtering before `response.write`.
  SSE relies on stock llama-server's single-line `data: <json>\n\n` format, passes
  pings/`[DONE]`/unparseable frames through unchanged, and falls open. When the client
  asked for `verbose: true`, the original request body and response bytes pass through
  untouched. `ProxyResponseMessage`/response hook stay minimal.
- **Rationale:** the 238-line abstraction was unnecessary for stripping one top-level
  field; llama-server API responses are not gzipped and use simple SSE framing. No
  external library beats this because SSE libraries discard raw framing and add deps.
- **Status:** supersedes the prior implementation entry; `make check` and
  `ruff format --check` pass; CLI-tested against fake upstream for JSON, single-line
  SSE with ping and `[DONE]`, verbose pass-through/false, forced `verbose: true`, and
  non-intercepted passthrough.

## 2026-12-18 — Park stripping helpers as dead code

- **Decision:** remove all verbose-stripping wiring (request flag, proxy/backend
  fields, dispatch, response-hook cleanup) and revert those files to `HEAD`;
  keep only the JSON/SSE stripping helpers in `backend/llama.py` as unused dead
  code for reference.
- **Rationale:** user wants to strip the implementation down and revisit the
  approach separately.
- **Status:** supersedes the prior simplify-verbose-stripping entries; `make check`
  passes.

## 2026-12-18 — Call interceptor hooks directly from proxy

- **Decision:** remove the queue/future message handoff. Delete `message.py`
  and `LlamaInterceptor.start()`; `LlamaProxy` receives the `LlamaInterceptor`
  and calls `handle_chat_completions(request)` before forwarding and
  `handle_chat_completions_response(request, response)` afterward on
  `INTERCEPTED_PATHS`. `App.build` constructs backend, interceptor, and proxy
  directly, and `App.run` simply runs `proxy.serve()`.
- **Rationale:** the interceptor and proxy live in one process; queues, futures,
  message classes, and the extra task only added indirection and lifecycle
  machinery.
- **Status:** `make check`, `ruff format --check`, and fake-upstream CLI smoke
  tests (intercepted request/response, verbose injection, streaming, passthrough)
  pass.

## 2026-12-18 — Move interception path gating into interceptor

- **Decision:** move `INTERCEPTED_PATHS` from `proxy.py` to `interceptor.py`.
  `LlamaProxy.handle` always calls the interceptor request/response hooks;
  `LlamaInterceptor` decides whether a path is intercepted and whether the
  request hook returns a rewritten body or `None`.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-18 — Per-request SSE transformer entities

- **Decision:** add `sse.py` with the `SseTransformer` protocol
  (`transform(chunk: bytes) -> bytes`) and `StripVerbose`, which rewrites only
  single-line `data: <json>\n\n` frames containing top-level `__verbose` and
  returns all other frames byte-exact. `LlamaInterceptor` returns an
  `InterceptedRequest(body, transformers)`, creating `StripVerbose()` unless the
  client explicitly requested `verbose: true`. `LlamaProxy` passes the
  transformer tuple through `LlamaBackendRequest`; `LlamaBackend.handle` buffers
  `text/event-stream` chunks into complete `\n\n` frames, applies each
  transformer in order, writes each frame, and flushes leftover bytes unchanged.
- **Rationale:** keep each transformer focused on one complete-frame
  manipulation while retaining backend ownership of network chunk boundaries
  and streaming.
- **Status:** replaces the dead stripping helpers; `make check`,
  `ruff format --check`, and fake-upstream CLI tests (fragmented SSE chunks,
  pings/malformed/DONE preservation, `verbose: true` pass-through, non-intercepted
  passthrough) pass.

## 2026-12-19 — Merge SSE transformer module into interceptor

- **Decision:** move `SseTransformer` and `StripVerbose` from `sse.py` into
  `interceptor.py` and delete `sse.py`. `backend/llama.py` imports
  `SseTransformer` only under `TYPE_CHECKING` to avoid a runtime import cycle.
- **Status:** `make check`, `ruff format --check`, and module import check pass.

## 2026-12-19 — Per-request response handler replaces response hook

- **Decision:** remove `LlamaInterceptor.handle_chat_completions_response` and
  its `LlamaProxy` call. Add a `ResponseHandler` protocol and a per-request
  `ChatCompletionsResponseHandler` created by `LlamaInterceptor`; carry it as
  `response_handler` in `InterceptedRequest` and `LlamaBackendRequest`.
  `LlamaBackend.handle` invokes it after `response.write_eof()`.
- **Status:** `make check`, `ruff format --check`, and import check pass.

## 2026-12-19 — Handle both SSE and JSON responses with transformers

- **Decision:** split the transformer protocol into `transform_sse(chunk: bytes)`
  and `transform_json(body: bytes)`. `StripVerbose` shares one JSON stripping
  helper between both methods, returning original bytes unchanged on parse
  failure/absent `__verbose` or non-single-line SSE frames. `LlamaBackend.handle`
  chooses by upstream `Content-Type`: SSE frames are transformed per complete
  `\n\n` frame, `application/json` bodies are buffered, transformed once, and
  written, and other types stream unchanged.
- **Status:** closes the non-stream JSON leak; `make check`,
  `ruff format --check`, and fake-upstream CLI tests (JSON and fragmented SSE
  stripping, `verbose: true` pass-through, passthrough path) pass.

## 2026-12-19 — Rename transformer protocol and methods

- **Decision:** rename `SseTransformer` to `ResponseTransformer` and its methods
  to `transform_frame(frame)` for complete SSE frames and
  `transform_body(body)` for complete JSON bodies.
- **Status:** `make check`, `ruff format --check`, and direct method smoke checks pass.

## 2026-12-19 — Add response reporter protocol with shared processor base

- **Decision:** add `ResponseProcessor` as the shared Protocol base for
  `ResponseTransformer` and the new `ResponseReporter` sibling. Reporters expose
  `report_frame(frame)` and `report_body(body)` and return `None`; they observe
  or record response data (for example slot identity) without changing bytes.
- **Status:** `make check` and `ruff format --check` pass.

- **Correction:** `ResponseProcessor` is a plain base class; `ResponseTransformer`
  and `ResponseReporter` are `ABC` subclasses with `@abstractmethod` framework
  methods so non-protocol stubs type-check.

## 2026-12-19 — Generalize intercepted processors to ResponseProcessor

- **Decision:** change `InterceptedRequest.transformers` to `processors` typed as
  `tuple[ResponseProcessor, ...]` (and propagate through
  `LlamaBackendRequest`). Backend processes each entry in order, dispatching
  `ResponseTransformer` to `transform_frame`/`transform_body` and
  `ResponseReporter` to `report_frame`/`report_body`. Moved the
  `LlamaBackend` import in `interceptor.py` under `TYPE_CHECKING` so the
  backend can import processor classes at runtime without a cycle.
- **Status:** `make check`, `ruff format --check`, import and direct processor
  smoke checks pass.

## 2026-12-19 — Make ResponseReporter generic over its future result

- **Decision:** make `ResponseReporter` generic over `T` and add a
  `future: asyncio.Future[T]` dataclass field where implementations report
  their result.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-19 — Make ResponseReporter generic with result field

- **Decision:** make `ResponseReporter` generic over `T` and declare a
  `result: T` field; `report_frame`/`report_body` remain abstract reporters
  that populate it.
- **Status:** `make check`, `ruff format --check`, and import check pass.

## 2026-12-19 — Add ReportSlot response reporter

- **Decision:** add `ReportSlot(ResponseReporter[int | None])`, which inspects
  complete SSE frames or raw JSON response bodies, reads
  `__verbose.id_slot`, and stores it in `result` (initially `None`). Malformed
  payloads, missing `__verbose`, and missing/non-int/non-bool slot values are
  ignored.
- **Status:** `make check`, `ruff format --check`, and direct reporter checks
  pass; not yet wired into `InterceptedRequest.processors`.

## 2026-12-19 — Include ReportSlot before StripVerbose in processor chain

- **Decision:** `LlamaInterceptor` always adds a `ReportSlot` processor for
  intercepted chat-completions requests; when stripping is needed, `StripVerbose`
  follows it so slot reporting sees the original `__verbose` frame/body before
  removal. Client-requested verbose still gets `ReportSlot` alone.
- **Status:** `make check`, `ruff format --check`, and direct processor-order
  checks pass.

## 2026-12-19 — Remove ResponseHandler protocol

- **Decision:** remove the unused `ResponseHandler` typing protocol; annotate
  `InterceptedRequest.response_handler` and `LlamaBackendRequest.response_handler`
  directly as `ChatCompletionsResponseHandler | None`.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-19 — Remove ChatCompletionsResponseHandler and response-handler seam

- **Decision:** delete `ChatCompletionsResponseHandler`, drop
  `InterceptedRequest.response_handler` and `LlamaBackendRequest.response_handler`,
  remove the proxy handoff and post-`write_eof()` backend call; response work is
  handled by the per-request processor chain only.
- **Status:** `make check`, `ruff format --check`, and import check pass.

## 2026-12-19 — Restore LlamaInterceptor response hook

- **Decision:** restore `LlamaInterceptor.handle_chat_completions_response(request, response)`
  with intercepted-path check and existing error-path TODO, and call it from
  `LlamaProxy.handle` after the backend returns.
- **Status:** `make check`, `ruff format --check`, and import check pass.

## 2026-12-19 — Pass response reporters to response hook

- **Decision:** `LlamaProxy.handle` filters `ResponseReporter` instances from
  `intercepted.processors` and passes them to
  `LlamaInterceptor.handle_chat_completions_response(request, response, reporters)`
  after the backend returns.
- **Status:** `make check`, `ruff format --check`, and import check pass.

## 2026-12-19 — Extract reported slot in response hook

- **Decision:** in `handle_chat_completions_response`, extract `slot` from the
  first `ReportSlot` in `reporters` (default `None`) and return early if
  missing.
- **Status:** `make check` and `ruff format --check` pass.

## 2026-12-20 — Specified store plugin instantiated into Store

- **Decision:** `App.build` sets `store.plugin = load(name)(config.path)` when a
  store plugin is specified; more than one specified name or a missing `--path`
  raises `ValueError`. No name specified leaves `Store.plugin` unset, as before.
- **Rationale:** `Store` holds a single plugin, so extra names must fail loudly
  rather than be silently dropped; a store plugin cannot exist without its
  directory.
- **Status:** `make check` passes. Verified with the dummy store plugin
  (discovered, instantiated with the configured path, held by the interceptor),
  the multiple/no-path/unknown-name errors, and the CLI flag reaching the loader.

## 2026-12-20 — Store-plugin checks move to config.load

- **Decision:** the "only one store plugin" and "store plugin requires --path"
  checks move from `App.build` to `config.load`; `App.build` keeps only the
  construction (`store.plugin = load(name)(path)`, asserting the path the
  config layer guarantees). Supersedes the placement in the entry above.
- **Rationale:** the checks validate what the user typed (the error even names
  the `--path` flag), which is config resolution, not wiring; constructing the
  plugin is composition, like the clients in `App.build`.
- **Status:** `make check` passes. Verified via `config.load`: valid dummy
  plugin builds and instantiates; multiple names and missing path raise
  `ValueError` at load time; unknown name still raises `LookupError` at build.

## 2026-12-20 — Config path is mandatory

- **Decision:** `path` must always be set (flag or config file); `config.load`
  raises `ValueError("path is required")` otherwise, with or without a store
  plugin. `Config.path` is now a plain `Path`, not `Path | None`.
- **Rationale:** the store directory is a standing part of the configuration,
  not an add-on required only by store plugins.
- **Status:** `make check` passes. Verified: missing path raises with and
  without a plugin (including via the CLI), multiple store plugins still
  raise, and path-plus-plugin builds with the plugin instantiated at `path`.

## 2026-12-20 — Store plugin config is a single value

- **Decision:** `store_plugins: list[str]` becomes `store_plugin: str | None`
  in the dataclass, the config file key, and the `--store-plugin` flag (no
  longer repeatable); the "only one store plugin" check is deleted.
- **Rationale:** `Store` holds exactly one plugin, so accepting a list only
  manufactured a validation error that the type itself can now prevent.
- **Status:** `make check` passes. Verified: flag and file both carry a single
  name, the dummy plugin instantiates from it, no-plugin still builds, missing
  path still raises, and the old plural file key is rejected as unknown.

## 2026-12-20 — Dummy is the default store plugin

- **Decision:** a store plugin is now always present: the config default for
  `store_plugin` is `"dummy"`, `Config.store_plugin` is a plain `str`, and
  `App.build` unconditionally sets `store.plugin`. The earlier "no plugin
  specified leaves `Store.plugin` unset" behavior is gone.
- **Rationale:** "no store" is not a supported mode; until a real store plugin
  is the default, the dummy stands in so the wiring always has an instance.
- **Status:** `make check` passes. Verified: unspecified config resolves to
  `dummy` and builds with a `DummyStorePlugin` at `path`; explicit names still
  override; missing `path` still raises. Note the host now fails to build at
  all when the dummy plugin is not installed (`LookupError: 'dummy'`).

## 2026-12-20 — Store takes its plugin in the constructor

- **Decision:** `Store` gains `__init__(plugin)` and `App.build` passes
  `load(config.store_plugin)(config.path)` straight in, instead of creating a
  bare `Store()` and assigning `store.plugin` afterwards.
- **Rationale:** a store without a plugin is not a supported state, so the
  constructor should make it unrepresentable; this also matches `Db` and
  `LlamaInterceptor`, which take their collaborators in `__init__`.
- **Status:** `make check` passes. Verified with the dummy plugin: build
  injects a `DummyStorePlugin` at `path`, and `Store()` with no argument now
  raises `TypeError`.

## 2026-12-20 — Proxy owns intercepted-path gating

- **Decision:** `INTERCEPTED_PATHS` moves from `interceptor.py` to `proxy.py`;
  `LlamaProxy.handle` calls the interceptor hooks only for those paths, and
  the path checks are removed from `LlamaInterceptor`. Supersedes the earlier
  "interceptor owns path gating" decision.
- **Rationale:** the proxy owns routing (it registers the catch-all route), so
  deciding which paths get intercepted is its job; keeping the constant in the
  interceptor would force a circular import.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: both chat paths are intercepted (`__verbose` stripped,
  `apply_template` and response hook called), and a non-chat path passes
  through untouched with no interceptor calls.

## 2026-12-20 — Proxy checks intercepted path once

- **Decision:** `LlamaProxy.handle` evaluates `request.path in INTERCEPTED_PATHS`
  once into `is_intercepted` and reuses it for both interceptor hooks, instead
  of repeating the membership test around the backend call.
- **Rationale:** one flow, one check; the backend call itself stays single and
  shared between the intercepted and pass-through cases.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results (both chat paths intercepted,
  other paths untouched, hooks called only for chat paths).

## 2026-12-20 — Intercepted flow in a single if

- **Decision:** `LlamaProxy.handle` has one `if request.path in
  INTERCEPTED_PATHS:` containing the whole intercepted flow (request hook,
  backend call with the intercepted body/processors, reporter filtering,
  response hook); the pass-through backend call sits below it. Supersedes the
  boolean-flag entry above.
- **Rationale:** chat completions are one flow — the branch should read as a
  single unit rather than two flags around a shared backend call.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results (both chat paths intercepted,
  other paths untouched, hooks called only for chat paths).

## 2026-12-20 — Rename INTERCEPTED_PATHS to CHAT_COMPLETIONS_PATHS

- **Decision:** the proxy's path set is named for what the paths are —
  `CHAT_COMPLETIONS_PATHS` — not the generic "intercepted".
- **Status:** `make check` passes; fake-upstream verification re-run with
  identical results.

## 2026-12-20 — Response hook takes the specific ReportSlot

- **Decision:** `InterceptedRequest` carries the `ReportSlot` the request hook
  created (`reporter: ReportSlot | None`), the proxy passes it directly, and
  `handle_chat_completions_response` takes `reporter: ReportSlot` instead of a
  generic `tuple[ResponseReporter[Any], ...]` it searched with `isinstance`.
- **Rationale:** the request hook always creates exactly one `ReportSlot` and
  the response hook is only called for chat completions after the backend ran,
  so the generic tuple-and-search added indirection without buying flexibility.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results (both chat paths intercepted,
  other paths untouched, response hook called only for chat paths).

## 2026-12-20 — No reporter field on InterceptedRequest

- **Decision:** revert the `reporter` field added to `InterceptedRequest` in
  the entry above; the dataclass stays `body` + `processors`. The proxy
  extracts the specific `ReportSlot` from `intercepted.processors` and passes
  it to the response hook, which keeps its specific `reporter: ReportSlot`
  signature.
- **Rationale:** `InterceptedRequest` should not grow a second channel for a
  value already present in `processors`.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results.

## 2026-12-20 — Proxy passes reporters as a type-keyed map

- **Decision:** the proxy collects `intercepted.processors` reporters into
  `{type(reporter): reporter}` and passes that dict to
  `handle_chat_completions_response`, which looks up `ReportSlot` in it.
  Supersedes the single-reporter extraction in the entries above.
- **Rationale:** with several reporter types in play, keying by concrete type
  lets the hook fetch exactly the reporter it needs without scanning a tuple.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results (both chat paths intercepted,
  other paths untouched, response hook called only for chat paths).

## 2026-12-20 — Response hook keys the reporters map directly

- **Decision:** the hook reads `reporters[ReportSlot].result` directly instead
  of `.get(...)` with a `None` guard.
- **Rationale:** on the chat-completions flow the `ReportSlot` reporter is
  always collected into the map; the guard only rechecked a known invariant.
- **Status:** `make check` passes; fake-upstream verification re-run with
  identical results.

## 2026-12-20 — Chat-completions flow extracted in proxy

- **Decision:** the intercepted flow moves from `LlamaProxy.handle` into
  `_handle_chat_completions`; `handle` only dispatches on the path and keeps
  the pass-through below.
- **Status:** `make check` and `ruff format --check` pass; fake-upstream
  verification re-run with identical results.

## 2026-12-20 — Store also takes the backend

- **Decision:** `Store.__init__` takes `(plugin, backend)`; `App.build`
  creates the `LlamaBackend` first and passes the same instance to both
  `Store` and `LlamaInterceptor`. The backend type is imported under
  `TYPE_CHECKING`, as in the interceptor, to avoid a circular import.
- **Status:** `make check` passes. Verified with the dummy plugin:
  `store.backend is app.backend`, and the fake-upstream proxy verification
  re-runs with identical results.

## 2026-12-20 — Store depends on the base Backend

- **Decision:** `Store` is typed against the base `Backend` (imported directly)
  instead of the concrete `LlamaBackend` under `TYPE_CHECKING`.
- **Rationale:** the base class already declares the slot `save`/`restore`
  operations `Store` needs and its module imports nothing internal, so the
  `TYPE_CHECKING` workaround for the concrete class's import cycle is gone.
- **Status:** `make check` passes; dummy-plugin build verified
  (`store.backend is app.backend`).

## 2026-12-20 — Response processors split out of the interceptor

- **Decision:** `ResponseProcessor`/`ResponseTransformer`/`ResponseReporter`,
  `StripVerbose`, and `ReportSlot` move from `interceptor.py` to the new
  `response_processors/` folder (`response_processors.py`, mirroring the
  `backend/` package shape). The backend and proxy import them from there;
  `interceptor.py` keeps `Interceptor`, `InterceptedRequest`, and
  `LlamaInterceptor`.
- **Rationale:** the backend must not depend on the interceptor — it only needs
  the processor types it dispatches to, and those now form a leaf module
  importing only the standard library.
- **Status:** `make check` and `ruff format --check` pass. Verified: importing
  `backend.llama` no longer loads `interceptor` or `store` modules, processors
  behave as before, and the fake-upstream proxy verification re-runs with
  identical results.

## 2026-12-20 — Interceptor becomes a folder

- **Decision:** the split processors live in a new `interceptor/` folder
  instead of `response_processors/`, and `interceptor.py` moves inside it as
  `interceptor/interceptor.py` alongside `interceptor/processors.py` (empty
  `__init__.py`, like `backend/`).
- **Rationale:** the processors belong with the interceptor concept; the
  backend importing `interceptor.processors` still pulls in only the leaf
  module, not the `LlamaInterceptor` implementation or its dependencies.
- **Status:** `make check` and `ruff format --check` pass. Verified: importing
  `backend.llama` loads `interceptor.processors` but not
  `interceptor.interceptor` or `store`, and the fake-upstream proxy
  verification re-runs with identical results.

## 2026-12-20 — Processors file keeps its response_processors name

- **Decision:** inside `interceptor/`, the processors file is
  `response_processors.py` (its name before the folder rename), not
  `processors.py`; imports updated accordingly.
- **Status:** `make check` passes; backend-import isolation and fake-upstream
  verification re-run with identical results.

## 2026-12-20 — Store gains a save-request queue

- **Decision:** `store.py` gains a `SaveRequest` dataclass with a single
  `slot: int` field, and `Store` owns `save_requests: asyncio.Queue[SaveRequest]`
  created empty in its constructor.
- **Rationale:** slot saves are handed to the store asynchronously rather than
  blocking the response path; producers enqueue a `SaveRequest` naming the
  slot to save.
- **Status:** `make check` passes. Verified: a `Store` instance carries an
  empty `asyncio.Queue`, and a `SaveRequest(3)` round-trips through it. Nothing
  enqueues or drains the queue yet.

## 2026-12-20 — Store plugin methods are id-keyed, not prefix-keyed

- **Decision:** `StorePlugin.save(filename: str) -> str` takes the slot file's
  filename and returns the plugin's id for the stored blob;
  `restore(id: str) -> str | None` takes that id and returns the slot filename,
  or `None` on a miss. Both the filename and the id are plain strings.
  Supersedes the `save(prefix, source)` / `restore(prefix, dest) -> int | None`
  signatures in the earlier store entries. `RungStorePlugin` and the dummy
  plugin follow.
- **Rationale:** the plugin becomes a plain blob store that owns files and
  knows nothing about tokens; token identity stays supervisor-side, where
  `Db.put(tokens, id, meta)` already maps the prefix blob to the id `TEXT` and
  `Db.find` returns `(id, SlotMeta)`. Prefix-keying the plugin duplicated that
  mapping in every plugin. Strings throughout also match the server's flat
  slot filename (joined to `--slot-save-path`; absolute paths are rejected).
- **Status:** `make check` passes. Verified signatures on `StorePlugin`,
  `RungStorePlugin`, and `DummyStorePlugin`, and that the dummy still
  instantiates. Nothing calls the plugin methods yet; wiring the `SaveRequest`
  consumer (backend save → parse tokens from the slot file → `plugin.save` →
  `Db.put`) and a filename-carrying backend restore remain.

## 2026-12-20 — Dummy store plugin is the identity

- **Decision:** `DummyStorePlugin.save(filename)` returns `filename` unchanged
  and `restore(id)` returns `id` unchanged, so the id and the slot filename are
  the same string under the dummy.
- **Rationale:** the dummy stands in for a real blob store; identity is the
  smallest behavior that honors the new signatures while a real plugin (which
  will copy the blob under its own id) is absent.
- **Status:** `make check` passes. Verified: `save("slot-0.bin")` and
  `restore("slot-0.bin")` both return `"slot-0.bin"`.

## 2026-12-20 — Store takes the Db instance

- **Decision:** `Store.__init__` takes `(plugin, backend, db)` and holds the
  `Db` as `self.db`. `App.build` creates the `Db` before the `Store` and
  passes the same instance to both `Store` and `LlamaInterceptor`.
- **Rationale:** the save consumer will `Db.put(tokens, id, meta)` right after
  `plugin.save` returns the id, so the store needs the db at hand; one shared
  instance also means one sqlite connection rather than two to the same file.
- **Status:** `make check` passes. Verified with the dummy plugin installed
  ephemerally (then uninstalled): `store.db is app.interceptor.db` and the db
  file is created at `config.db`.

## 2026-12-20 — Store text prefixes again, not token prefixes

- **Decision:** revert `prefixes.prefix` from `BLOB` to `TEXT PRIMARY KEY` and
  remove `_pack_tokens`. `Db.find(text: str)`, `Db.put(prefix: str, id, meta)`,
  and `Db.delete(prefix: str)` take the rendered text prefix directly again.
  Supersedes the 2026-12-17 "Store token prefixes as BLOB" entry.
- **Rationale:** explicit direction to change it back to text. The longest-prefix
  SQLite query is unchanged; only the key type and packing are removed. No
  caller of `Db.find`/`put`/`delete` exists in `src/` yet, so the revert is
  confined to `db.py`.
- **Status:** `make check` and `ruff format --check` pass. Verified on a fresh
  db: schema declares `prefix TEXT PRIMARY KEY`, longest-match and
  shorter-prefix lookups hit, non-prefix misses, and `delete` removes the row.
  Existing BLOB-schema db files are not migrated (`CREATE TABLE IF NOT EXISTS`
  is a no-op for them) and must be recreated.

## 2026-12-20 — Response hook receives the InterceptedRequest

- **Decision:** `LlamaInterceptor.handle_chat_completions_response` now takes
  `(request, intercepted, response, reporters)`; `LlamaProxy` passes the
  `InterceptedRequest` returned by `handle_chat_completions` alongside the
  original request and the reporters dict.
- **Rationale:** the response hook previously saw only the slot reporter; the
  intercepted body and processors are now in hand there too, so later store
  wiring can use the forwarded body without re-deriving it from the raw
  request.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: both chat paths strip `__verbose`, response hook fires twice
  and receives `intercepted` with the forwarded body and processors.

## 2026-12-20 — Restore token BLOB prefixes (reverts the text revert)

- **Decision:** `db.py` goes back to `prefix BLOB PRIMARY KEY` with
  `_pack_tokens` and token-sequence `Db.find`/`put`/`delete`, exactly as before
  the same-day text change (which had been committed together with the
  intercepted-request wiring in `118dfcf`; only the `db.py` part is undone).
  Supersedes the 2026-12-20 "Store text prefixes again" entry; the 2026-12-17
  BLOB rationale stands again.
- **Rationale:** explicit direction to revert the db change.
- **Status:** `make check` and `ruff format --check` pass. Verified the working
  `db.py` is identical to its pre-text-change version, and on a fresh db:
  schema declares `BLOB`, longest-match and shorter-prefix lookups hit, miss
  returns `None`, and `delete` works.

## 2026-12-20 — apply_template moves to the response hook

- **Decision:** remove `backend.apply_template(body)` from
  `handle_chat_completions`; `handle_chat_completions_response` now calls
  `backend.apply_template(json.loads(intercepted.body))` after the
  `slot is None` check, when `intercepted.body` is present. The rendered
  prompt is still discarded; no tokenize step exists yet.
- **Rationale:** explicit direction to remove it from the request hook and move
  it to the response hook, where the intercepted body is now passed in. The
  request hook is back to only rewriting the body (`verbose`) and building
  processors.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: `apply_template` still fires once per intercepted chat
  request (2 total), responses still strip `__verbose`, non-chat paths
  untouched.

## 2026-12-20 — Tokenize the rendered prompt in the response hook

- **Decision:** add `LlamaBackend.tokenize(prompt: str) -> list[int]` posting
  `{"content": prompt, "add_special": true}` to `{upstream}/tokenize` and
  returning `payload["tokens"]` (like `apply_template`, llama-specific, so it
  lives on `LlamaBackend` only, not the abstract `Backend`).
  `handle_chat_completions_response` captures the rendered prompt and calls
  `tokenize(prompt)`; the token list is discarded for now.
- **Rationale:** tokenizing the rendered prompt approximates the slot's prompt
  token list for later store keying. `add_special=true` matches the server's
  internal chat tokenization (`add_special=true, parse_special=true`; the
  endpoint defaults `add_special` to `false` and `parse_special` to `true`).
  Assigning the result to a variable would trip `F841` — nothing consumes the
  tokens yet (`SaveRequest` carries only `slot`), so carrying them to the
  store consumer stays follow-up wiring.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: `/tokenize` fires once per intercepted chat request with
  `{"content": <rendered prompt>, "add_special": true}`.

## 2026-12-20 — SaveRequest carries tokens

- **Decision:** `SaveRequest` gains a required `tokens: list[int]` field
  alongside `slot: int` (no default).
- **Rationale:** the tokenized rendered prompt now has a carrier for the later
  store consumer (`Db.put(tokens, ...)` after the slot save). A required field
  is used instead of a default empty list so a save request cannot silently
  carry an empty token prefix.
- **Status:** `make check` and `ruff format --check` pass. Verified
  `SaveRequest(3, [1, 2, 3])` round-trips. Nothing enqueues yet — the response
  hook still discards the tokenize result until the enqueue wiring lands.

## 2026-12-20 — Response hook enqueues SaveRequest

- **Decision:** after tokenizing, `handle_chat_completions_response` captures
  the result and enqueues `SaveRequest(slot, tokens)` on
  `store.save_requests`. This supersedes the discard behavior in the
  tokenize entry above.
- **Rationale:** the queue is the handoff to the future store consumer
  (backend slot save → `plugin.save` → `Db.put(tokens, id, meta)`); nothing
  drains it yet.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: a chat request queues
  `SaveRequest(slot=3, tokens=[1, 2, 3])` (slot from `__verbose.id_slot`,
  tokens from `/tokenize`), and a non-chat request queues nothing.

## 2026-12-20 — Store drains save requests in App.run

- **Decision:** `Store.drain_save_requests()` loops on `save_requests`:
  `backend.save(slot)`, then `plugin.save(f"slot-{slot}.bin")` (id discarded),
  with `task_done()` in a `finally`. `App` gains a `store` field and
  `App._run` starts the drainer as a background task alongside
  `proxy.serve()`, cancelling and awaiting it on shutdown; `App.run` now
  runs `_run`. Deliberately minimal: no `Db.put` yet.
- **Rationale:** the queue needs a consumer or it grows unboundedly. `Db.put`
  waits on an undecided `SlotMeta` source (no slot-file parser or config
  source exists yet, per the earlier metadata notes), so this step stops at
  `plugin.save`. The filename derivation duplicates `LlamaBackend.save`'s
  internal `slot-{id}.bin` until `backend.save` surfaces it. An exception in
  save/plugin propagates and ends the drainer — no error policy invented yet.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream with the dummy plugin: a chat request drains to
  `POST /slots/3?action=save&filename=slot-3.bin`, queue empties, and
  `App.build` (dummy installed ephemerally, then removed) wires
  `app.store is app.interceptor.store`.

## 2026-12-20 — Drainer runs only when the proxy is idle

- **Decision:** `Proxy` tracks `in_flight_requests` and an `idle`
  `asyncio.Event` (set iff zero in flight); `LlamaProxy.handle` increments on
  entry, clears `idle`, and decrements/sets `idle` at zero in a `finally`.
  `Store.drain_save_requests(idle)` awaits `idle` both before dequeuing and
  again before starting each save, so a request is never *started* while the
  proxy is handling another request. `App._run` passes `proxy.idle`.
  Supersedes the ungated drain loop in the entry above.
- **Rationale:** explicit direction that the drainer should run when serve is
  idle, not merely interleave at `await` points mid-request. The pre-dequeue
  wait alone is racy (a request arriving between the check and the dequeue
  would be overtaken), hence the second wait after dequeue. Once a save has
  started it may still interleave at its own `await`s with a newly arriving
  request — true exclusivity would require blocking new requests, which is
  not wanted. `serve()` remains the lifecycle-primary task; this gate only
  governs when drain work *starts*.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream with the dummy plugin: a `SaveRequest` queued during a slow
  in-flight request does not call `/slots/...` until that request completes
  (then drains), normal chat flow still drains to
  `POST /slots/3?action=save&filename=slot-3.bin`, and `App.build` still
  wires `app.store` with `proxy.idle` initially set.

## 2026-12-20 — App._run uses TaskGroup

- **Decision:** `App._run` is `async with asyncio.TaskGroup()` creating
  `proxy.serve()` and `store.drain_save_requests()` as sibling tasks,
  replacing the manual `create_task` + `try/finally` cancel used in the
  drainer entry above.
- **Rationale:** explicit direction to just use TaskGroup. Both tasks run at
  the same time, interleaving at `await` points; if either raises, TaskGroup
  cancels the other.
- **Status:** `make check` and `ruff format --check` pass. Verified with stub
  proxy/store: both ticked 5 times while running together, and cancelling
  `_run` stops both cleanly. Note the discrepancy: the previous entry claims
  idle-gated draining (`proxy.idle`, `in_flight_requests`) was implemented and
  verified, but no such code exists in `src/` or git history — the drainer
  here is the plain no-argument loop. That entry is not relied on.

## 2026-12-20 — Idle gating actually implemented

- **Decision:** implement the idle gate described earlier: `Proxy` tracks
  `in_flight_requests` and an `idle` event (set iff zero in flight);
  `LlamaProxy.handle` increments/clears on entry and decrements/sets at zero
  in a `finally`. `Store.drain_save_requests(idle)` awaits `idle` before
  dequeuing and again before starting each save. `App._run` (TaskGroup)
  passes `proxy.idle`. Resolves the discrepancy noted in the previous entry.
- **Rationale:** explicit direction that the drainer should run when the
  proxy is idle. The second wait after dequeue closes the race where a
  request arrives between the first check and the dequeue.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: a `SaveRequest` queued during a slow in-flight request does
  not call `/slots/...` until that request completes (then drains), and the
  normal chat flow still drains to
  `POST /slots/3?action=save&filename=slot-3.bin`.

## 2026-12-21 — Slot metadata comes from llama API only

- **Decision:** metadata for `Db.put` must come from llama-server's API only;
  no supervisor config-supplied model/runtime identity. Supersedes the
  config-supplied option proposed in discussion.
- **Rationale:** explicit direction. Checked against local upstream
  (`server-context.cpp` `get_res_props`/`get_res_model_info`, `server-task.cpp`
  `task_params::to_json`): `/props`+`/models` expose `n_ctx` (slot ctx),
  `total_slots`, `build_info`, `chat_template` (hashable), model
  alias/path/ftype and weak meta (vocab, sizes), and LoRA id/scale pairs.
  They do not expose model hash (`digest` is explicitly dummy `""`), KV cache
  types, flash-attn, RoPE/YaRN parameters, SWA/unified flags, mmproj/draft
  hashes, or slot/mtmd format versions; the slot-save response carries only
  `n_saved`. Most required `SlotMeta` fields therefore have no API source.
- **Status:** decision only, nothing implemented. `Db.put` still uncalled and
  the drainer still discards the plugin id. Next decision: trim `SlotMeta`
  to API-obtainable fields (plus blob `sha256`/`size` and `plugin`), or make
  the unobtainable fields optional.

## 2026-12-21 — Trim SlotMeta to API-obtainable fields

- **Decision:** thorough API mapping (two parallel research passes over
  `/props`, `/models`, `/slots`, `/lora-adapters`, `/metrics`, verbose
  `generation_settings`, and slot save/restore replies in local upstream)
  found only these safely obtainable: `size` (slot-save response
  `n_written`, exact bytes written), `n_ctx` (`/props`
  `default_generation_settings.n_ctx`, per-slot), `n_parallel` (`/props`
  `total_slots`), `build_info` (`/props`), `chat_template_sha256` (hash of
  the `/props` `chat_template` string). `SlotMeta` keeps exactly those plus
  `plugin` (supervisor-known provenance, not a llama API value). Everything
  else is removed: blob `sha256` (no bytes/hash via API), `model_sha256`
  (`digest` explicitly dummy `""`), KV types, flash-attn, all RoPE/YaRN
  fields, `swa_full`, `kv_unified`, format versions (file-only), mmproj/
  draft hashes, `lora_sha256`/`lora_scales` (ids only; effective scales not
  reliably readable — empty per-request map falls back to globals), `media`
  (capability booleans only), and `plugin_data`. Router-mode `status.args`
  can reveal explicitly-set CLI options, but absence proves nothing and
  resolved values differ, so it is not a safe source. API identity fields
  not previously in the schema (model path/alias/ftype, meta sizes) were not
  added. Supersedes the flat-fields and plugin-data entries' field lists.
- **Rationale:** explicit direction to research what can be safely obtained
  via API and remove everything else. Required fields without a source made
  `Db.put` impossible to populate honestly.
- **Status:** `make check` and `ruff format --check` pass. Verified the
  trimmed dataclass (6 fields) round-trips through `to_json`/`from_json`
  and `Db.put`/`find`, and a pre-trim 32-field payload is rejected as
  unknown fields. No existing rows are affected (`Db.put` was never called
  in `src/`); any scratch dbs with old meta must be recreated. Still
  pending: drainer capture of the plugin id, `size` from the save response
  (backend `save` currently discards it), and a `/props` fetch for the
  remaining fields.

## 2026-12-21 — SlotMeta keeps only build_info and plugin

- **Decision:** trim `SlotMeta` further to exactly `build_info: str` and
  `plugin: str`. Supersedes the field list in the previous entry (including
  the API-obtainable `size`, `n_ctx`, `n_parallel`, and
  `chat_template_sha256`, which are removed anyway).
- **Rationale:** explicit direction to keep only those two.
- **Status:** `make check` and `ruff format --check` pass. Verified the
  two-field dataclass round-trips through `to_json`/`from_json` and
  `Db.put`/`find`, and the previous six-field payload is rejected as unknown
  fields. Still pending: drainer capture of the plugin id and a `/props`
  fetch for `build_info` (plus passing the configured plugin name into the
  store).

## 2026-12-21 — Drainer saves to Db

- **Decision:** `Backend.save` now returns the slot filename (`str`);
  `LlamaBackend.save` sends it in the JSON body (`{"filename": ...}` with
  `?action=save`), as the server requires, instead of as a query param.
  `LlamaBackend` gains `props()` (`GET /props`). `Store` takes the configured
  `plugin_name` and its backend is typed `LlamaBackend` (like the
  interceptor, for the llama-specific `props` call). The drainer now ends
  with `Db.put(request.tokens, plugin.save(filename),
  SlotMeta(build_info=<props>, plugin=plugin_name))`, fetching `build_info`
  from `/props` on each save.
- **Rationale:** `Db.put` is the point of the queue; `build_info` is the only
  remaining llama-API field, and the plugin name is supervisor-known from
  config (`App.build` passes `config.store_plugin`).
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream with the dummy plugin: saves drain only while idle,
  `/slots/3` receives `{"filename": "slot-3.bin"}` in the body, and both
  queued saves land in the Db as
  `('slot-3.bin', SlotMeta(build_info='b(test)', plugin='dummy'))` /
  `('slot-7.bin', ...)`. `App.build` wiring verified with the dummy installed
  ephemerally (then removed). `restore` still sends its filename as a query
  param and does not yet use the Db — untouched by this change.

## 2026-12-21 — Plugin name is a class constant, not a Store argument

- **Decision:** `StorePlugin` declares a `NAME: str` class attribute;
  `DummyStorePlugin.NAME = "dummy"` sets it. The drainer uses
  `self.plugin.NAME` for `SlotMeta.plugin`. `Store` loses the `plugin_name`
  constructor argument added in the previous entry, and `App.build` passes
  only `(plugin, backend, db)` again.
- **Rationale:** explicit direction to put a constant in the class instead of
  passing the name in. The plugin stamps its own identity; `Store` no longer
  needs the configured name threaded through.
- **Status:** `make check` and `ruff format --check` pass. Verified against a
  fake upstream: Db rows still land with `plugin='dummy'`, now sourced from
  `DummyStorePlugin.NAME`; `App.build` wiring re-verified with the dummy
  installed ephemerally (then removed).

## 2026-12-21 — Client and StorePlugin share a Plugin base

- **Decision:** new `plugin.py` module with `Plugin`, a `@runtime_checkable`
  empty `Protocol`. `Client(Plugin, Protocol)` and
  `StorePlugin(Plugin, ABC)` both inherit it; their own contracts are
  unchanged (`Client.process`, `StorePlugin.__init__(path)` + sync
  `save`/`restore`).
- **Rationale:** explicit direction that the two plugin kinds should have a
  common base class. `Plugin` being a Protocol satisfies the `Client`
  protocol inheritance rule (a typed Protocol cannot inherit a plain class),
  while `StorePlugin` keeps its ABC behaviour on top of it.
- **Status:** `make check` and `ruff format --check` pass. Verified
  `GenericClient`, `OpenCodeClient`, `RungStorePlugin`, and
  `DummyStorePlugin` are all `Plugin` subclasses/instances, the dummy still
  instantiates and saves, and the loader's per-kind `_check` still accepts
  each kind and rejects cross-kind classes. Note: the two entries above
  describe drainer/`NAME` work that is not in the current code (same
  ahead-of-code pattern as the earlier idle entry before it was implemented).

## 2026-12-21 — Plugin resolution moves into plugin.py

- **Decision:** `loader.py` is deleted; its resolver (`discover()`, `load()`,
  `_check()`) moves verbatim into `plugin.py` alongside the `Plugin` base.
  The entry-point group → base-class mapping is built lazily inside
  `discover()` with local imports of `Client`/`StorePlugin`, because
  `client.py` and `store.py` both top-level import `Plugin` from
  `plugin.py` — a top-level kinds mapping there would be circular. `app.py`
  (the only in-repo caller) now imports `load` from `.plugin`.
- **Rationale:** explicit direction to move the plugin resolve code to
  `plugin.py`, where the common base already lives; one home for plugin
  identity and resolution.
- **Status:** `make check` and `ruff format --check` pass. Verified:
  fresh-interpreter imports of `plugin`, `client`, `store`, and `app` all
  succeed standalone (no circular import); with dummy + open-code installed
  ephemerally (then removed), `discover()`/`load()` return both plugins,
  cross-kind `_check` still rejects, and `App.build` wires store and clients
  as before. No `loader` references remain in `src/`.

## 2026-12-21 — Plugin carries its config name in a `name` field

- **Decision:** `Plugin` gains one field, `name: str`. `App.build` passes the
  config-specified name into the constructor: store plugins get
  `(config.store_plugin, config.path)` (`StorePlugin.__init__(name, path)`,
  `RungStorePlugin` likewise), clients get `(name,)` (`Client.__init__(name)`;
  `GenericClient` and the built-in `OpenCodeClient` implement it). The dummy
  needs no change (it inherits `StorePlugin.__init__`). Supersedes the
  earlier ahead-of-code `NAME` class-constant entry.
- **Rationale:** explicit direction to add one field so a plugin knows the
  name it was configured with; previously the name was used only as the
  `load()` lookup key and discarded, leaving `SlotMeta.plugin` unsourced.
- **Status:** `make check` and format check pass. Side effect found and
  fixed during verification: `name` is a non-method protocol member, so
  `issubclass(obj, Client)` raises `TypeError` and `discover()` silently
  skipped client plugins; `_check` now falls back to `base in obj.__mro__`
  in that case (same nominal-subclass semantics). Verified with dummy +
  open-code installed ephemerally (then removed): `App.build` yields
  `store.plugin.name == 'dummy'` and `clients['open-code'].name ==
  'open-code'`, both are `Plugin` instances, cross-kind and non-class
  `_check` inputs still rejected, dummy `save` unchanged.

## 2026-12-21 — Plugin name is a creator-defined class constant

- **Decision:** the name is a class constant, not a constructor argument.
  `Plugin` declares `NAME: str`; each plugin class defines it (`"dummy"`,
  `"open-code"`, plus `"generic"`/`"rung"` for the in-repo stubs). Constructors
  revert: `StorePlugin.__init__(path)`, `RungStorePlugin(path, ...)`, `Client`
  has no `__init__` contract, and `App.build` passes no name. `_check` now also
  verifies the class's `NAME` equals the entry-point name it was discovered
  under, so the constant can be trusted to match the config-specified name.
  Supersedes the previous entry's constructor-injected `name` field, and
  reinstates the earlier `NAME` direction now on the common `Plugin` base for
  both plugin kinds.
- **Rationale:** explicit correction — a plugin's name is part of its own
  identity, defined by its creator in the class, not threaded through the
  supervisor's constructors.
- **Status:** `make check` and format check pass. The `_check` MRO fallback
  from the previous entry is retained (`NAME` is still a non-method protocol
  member). Verified with dummy + open-code installed ephemerally (then
  removed): discovery finds both, `App.build` yields
  `store.plugin.NAME == 'dummy'` and `clients['open-code'].NAME ==
  'open-code'` (each equal to its config name), dummy `save` unchanged, and
  `_check` rejects both a `NAME` mismatch (`'wrong' declares NAME='dummy'`)
  and cross-kind classes.

## 2026-12-21 — Drainer saves to Db (implemented)

- **Decision:** implements the earlier ahead-of-code "Drainer saves to Db"
  entry, with the plugin name sourced from the class constant (not a
  `plugin_name` constructor argument). `Backend.save` returns the slot
  filename (`str`); `LlamaBackend.save` sends it in the JSON body
  (`{"filename": ...}` with `?action=save`), as the server requires, instead
  of as a query param. `LlamaBackend` gains `props()` (`GET /props`).
  `Store`'s backend is typed `LlamaBackend` (via `TYPE_CHECKING`, like the
  interceptor, for the llama-specific `props` call). The drainer ends with
  `Db.put(request.tokens, plugin.save(filename),
  SlotMeta(build_info=props["build_info"], plugin=self.plugin.NAME))`,
  fetching `build_info` from `/props` on each save. `restore` is untouched
  (still sends its filename as a query param and does not yet use the Db).
- **Status:** `make check` and format check pass. Verified against a fake
  upstream: `/slots/3?action=save` receives `{"filename": "slot-3.bin"}` in
  the body, and the Db row is the plugin-returned id (a fake plugin returning
  `stored:slot-3.bin` proved the plugin's id, not the filename, is stored)
  with `SlotMeta(build_info='b(test)', plugin='fake')`.

## 2026-12-21 — Slot save uses a random filename

- **Decision:** `LlamaBackend.save` generates `f"{uuid.uuid4().hex}.bin"`
  instead of the deterministic `slot-{id}.bin`. Supersedes the filename part
  of the previous entry; the JSON-body transport and Db write are unchanged.
- **Status:** `make check` and format check pass. Re-verified against the
  fake upstream: the posted filename is a 32-char hex `.bin` name and the Db
  row stores the plugin-returned id for that random name.

## 2026-12-21 — Store gains a restore signature

- **Decision:** `Store` gains `async def restore(slot: int, tokens:
  list[int]) -> bool` as a signature only (body raises
  `NotImplementedError`, like `RungStorePlugin`'s stubs; `ty` rejects a
  `...` body under a `bool` return). The parameters mirror `SaveRequest`:
  the slot to restore into plus the prompt tokens to look up. Intended
  implementation, when asked: `Db.find(tokens)` → `plugin.restore(id)` →
  backend restore — which still needs a filename-carrying backend restore
  (current `Backend.restore(id)` sends a query-param filename).
- **Status:** `make check` and format check pass. Nothing calls it yet.

## 2026-12-21 — Store.restore drops the slot parameter

- **Decision:** `Store.restore` is now `restore(tokens: list[int]) -> bool`.
  The `slot` parameter from the previous entry is removed (superseded): no
  slot is chosen before the request is forwarded, and the Db/plugin lookup
  needs only the tokens. The intended implementation's backend-restore step
  (slot + filename) is left for when the restore flow is actually wired.
- **Status:** `make check` and format check pass.

## 2026-12-21 — Store.restore resolves Db id to slot filename

- **Decision:** `Store.restore(tokens)` now does the first half of restore:
  `Db.find(tokens)` → plugin id → `plugin.restore(id)` → slot filename. The
  return type changes from `bool` to `str | None` (the filename, or `None`
  on a Db miss or plugin miss), since with no slot parameter the filename is
  the product and the backend-restore step is not part of this change. The
  method stays `async` for that later backend step. Supersedes the return
  type in the previous two entries.
- **Status:** `make check` and format check pass. Verified with a fake
  plugin: empty Db → `None`, exact hit → the plugin's filename for the
  stored id, longer prompt → longest-prefix hit filename, plugin miss →
  `None`.

## 2026-12-21 — Store.restore calls the backend with the filename

- **Decision:** `Store.restore` is now `restore(slot: int, tokens:
  list[int]) -> bool`: `Db.find(tokens)` → `plugin.restore(id)` →
  `backend.restore(slot, filename)`, returning `False` on a Db or plugin
  miss (backend not called) and `True` after a successful backend restore.
  `slot` returns because llama's restore endpoint is per-slot
  (`/slots/{id}`), superseding the slot-drop and `str | None` return of the
  previous two entries. `Backend.restore` becomes filename-carrying
  (`restore(id, filename)`); `LlamaBackend.restore` sends the filename in
  the JSON body with `?action=restore`, mirroring save, instead of the old
  query-param `slot-{id}.bin`.
- **Status:** `make check` and format check pass. Verified against a fake
  upstream: a hit posts `{"filename": "file-for-stored:abc123.bin"}` to
  `/slots/3?action=restore` and returns `True` (longest-prefix hits restore
  into the requested slot too); empty-Db and plugin-miss cases return
  `False` with no backend call.

## 2026-12-21 — Request hook tokenizes and calls restore

- **Decision:** `LlamaInterceptor.handle_chat_completions` now runs
  `apply_template(body)` → `tokenize(prompt)` → `store.restore(0, tokens)`
  before returning the intercepted request, so a cached prefix is restored
  into slot 0 ahead of forwarding. Slot 0 is an explicit placeholder
  assumption: the hook runs before forwarding, so no slot is known yet, and
  the request is not pinned with `id_slot` — slot selection/pinning is a
  later decision. The response hook is unchanged (it still tokenizes again
  to enqueue the save).
- **Status:** `make check` and format check pass. Verified through a real
  HTTP request to the hook: template and tokenize are called, the seeded Db
  hit reaches the backend restore as `(0, filename)`, and the forwarded
  body still carries `verbose: true`.

## 2026-12-21 — Real Qwen4 server test: mechanics work, reuse blocked by checkpoints=0

- **Finding:** tested end-to-end against the running Qwen4-35B-A3B server
  (`-np 1`, `:8081`, `--slot-save-path .../cache/prefixes`,
  `--ctx-checkpoints 0`) through the supervisor on `:18080` with the dummy
  plugin. Save side fully works against the real server: cold request
  (1206 prompt tokens) → idle drainer save → Db row (random `.bin` id,
  `build_info='b1-72a780e'`, `plugin='dummy'`) and a 74,956,452-byte slot
  file in the save path. Erasing slot 0 (`n_erased=1213`) and repeating the
  identical request still reprocessed all 1206 tokens (`cache_n=0`,
  `prompt_n=1206`) despite the hook's restore — and a direct upstream
  erase→restore→chat sequence reproduced it (`n_restored=1213`, then
  `cache_n=0`), ruling out the supervisor. Token identity also ruled out:
  Db key == fresh apply-template+tokenize == the slot file's packed tokens
  over all 1206 prompt tokens (+7 generated). Root cause in server code:
  for SWA/hybrid memory, `server_prompt::get_reuse`
  (`server-slot-sched.cpp`) forces full re-processing (`n_past=0`) when no
  context checkpoint covers the prefix; this server runs with
  `--ctx-checkpoints 0` (default 32), so restored state is loaded but never
  reused. Effective restore on this server requires relaunching it with
  checkpoints enabled (not done here — that server is in live use).
- **Status:** test artifacts cleaned up (test slot erased, both `.bin`
  files removed, supervisor stopped, dummy plugin uninstalled). Re-test
  after relaunching the server with `--ctx-checkpoints` enabled (default
  32) using the same script (`/tmp/opencode/real_restore_test.py`).

## 2026-12-21 — Correction: ctx-checkpoints=0 is not the blocker; post-generation save is

- **Decision:** supersedes the root-cause claim in the previous entry. The
  previous implementation (`local-inference/tools/kv-cache.py`, which this
  server is configured to use) works at `--ctx-checkpoints 0` — Qwen4's
  `run.sh` sets `CTXCP=0` deliberately ("checkpoints are dead weight here;
  cache-reuse is disabled on hybrid") — because it never needs a rewind:
  `prefill` leaves the slot holding *exactly* `ids` (`/completion`,
  `n_predict: 1`, sampled token never fed back), `save_node` asserts
  `n_saved == len(ids)`, nodes are trimmed (`TRIM=2`) so a restored node is
  always a strict prefix of the next prompt, and `select_node` only picks
  nodes that are exact prefixes. The hybrid DeltaNet state therefore only
  ever extends forward. Our implementation instead saves the
  post-generation state (prompt + generated tokens, 1213 vs the 1206-token
  Db key) and restores it for an identical prompt, which asks the server to
  roll the recurrent state back 7 tokens — impossible without a checkpoint.
  Fix direction (not yet implemented): copy the previous save discipline in
  the drainer — re-prefill exactly the Db tokens (`n_predict: 1`) while
  idle, then slot-save and assert `n_saved == len(tokens)`, storing a
  trimmed strict prefix. (Enabling `--ctx-checkpoints` on the server would
  likely also make the current post-generation save/restore work —
  checkpoints are created at user-message starts and just before the last
  few prompt tokens, and `get_reuse` loads the one covering the divergence
  point — but that is the configuration Qwen4's `run.sh` deliberately
  disables after measuring it as dead weight, and it requires relaunching
  the live server. The exact-prefix save discipline above achieves the
  same reuse at `ctx-checkpoints 0` with no server change.)
- **Status:** correction recorded; no code change yet. Retest should use a
  *longer* follow-up prompt (extension case) after a prompt-only save, not
  an identical repeat.

## 2026-12-21 — Project works in pwd: example working directory

- **Decision:** supersedes the XDG config/state defaults and the mandatory
  `path`. Defaults are now `./config.toml`, `./cache.db`, and `./store`
  relative to the current working directory (`default_path`,
  `default_db_path`, `default_store_path` in `config.py`); relative
  `path`/`db` values in a config file also resolve against the cwd.
  `App.build` creates the store directory alongside the db parent. Added
  `example/` as a ready-to-copy working directory: `config.toml`
  (upstream `:8081`, port `18080` because `:8080` is open-webui here,
  `path = "store"`, `db = "cache.db"`), `store/.gitkeep`, and a `.gitignore`
  for `cache.db` and `store/*.bin`. Slot files only land in `store/` when
  llama-server itself is launched with `--slot-save-path` pointing at the
  working directory's `store/` (the dummy plugin is identity and moves
  nothing).
- **Status:** `make check` and format check pass. Verified `load(None)` in
  an empty directory resolves all three defaults under that directory, and
  a no-flag `serve` from `example/` (dummy installed ephemerally, then
  uninstalled) proxies `/props` (`build_info='b1-72a780e'`) and creates
  `cache.db` with the `prefixes` table in the working directory.

## 2026-12-21 — Own the backend: remove `upstream` from config and CLI

- **Decision:** the supervisor owns and runs the llama-server backend from
  now on, so the backend address is no longer user configuration. Removed
  `upstream` from `Config`, the config defaults/file keys, the `load()`
  overrides, and the `--upstream` CLI flag (and from `example/config.toml`
  and the README snippet). `App.build` constructs `LlamaBackend()` with no
  address; `LlamaBackend.__init__` keeps an internal default
  (`http://127.0.0.1:8081`, today's value) until backend launching picks
  the address itself. Launching the backend process is a later step.
- **Status:** `make check` and format check pass. Verified `serve --help`
  no longer lists `--upstream`, `--upstream` is rejected as unrecognized,
  `example/config.toml` loads with no `upstream` on `Config`, and
  `LlamaBackend().upstream` is the internal default. Not committed.

## 2026-12-21 — Supervisor launches the backend: backend/model config, backends/ convention

- **Decision:** `LlamaBackend` owns the llama-server process. Config gains
  required `backend` (the llama-server binary, run exactly as given) and
  `model` (GGUF path) plus flat `backend_args` passthrough; CLI mirrors them
  as `--backend`/`--model`/`--backend-arg`, and `load()` fails loud when
  either is missing. `start()` spawns the binary with `-m model` and the
  user `backend_args` first, then supervisor-injected `--host 127.0.0.1
  --port 8081 --slot-save-path <store path>` (injected last so they win),
  logs inherited, and polls `props()` until ready — raising if the child
  exits first. `stop()` terminates, waits 10s, then kills. `App._run`
  starts the backend before the TaskGroup, adds a `supervise()` task that
  raises if the child dies mid-run, and stops the backend in `finally`.
  `example/backends/` is the convention for downloaded releases side by
  side (`.gitkeep` tracked, release trees gitignored); switching release
  is editing `backend` and restarting. Known fixed-port caveat: if another
  llama-server already owns `:8081`, the readiness poll is answered by that
  server and the child's bind failure is masked (observed in verification).
- **Status:** `make check` and format check pass. Verified: help/required
  errors (`backend is required`); direct `LlamaBackend` lifecycle on spare
  ports (start/`props`/tokenize, stop frees the port, `/bin/false`
  early-exit raises, `supervise()` raises on child death); full `serve`
  from `example/` with the 0.5B coder model via a symlinked release in
  `backends/` (test driver patched the internal port to 18081 only): proxy
  `/props`, chat completion, slot `.bin` in `example/store/`, Db row,
  SIGINT exit 0 with both ports free. Dummy plugin installed ephemerally
  then uninstalled; test artifacts cleaned. Not committed.

## 2026-12-21 — Fold model into backend_args

- **Decision:** supersedes the separate required `model` key in the entry
  above. The supervisor never uses the model — it was only forwarded as
  `-m` in the launch argv (not part of the cache key or `SlotMeta`) — so
  `model` is removed from `Config`, the config defaults/file keys, the
  `load()` overrides, the `--model` CLI flag, and `LlamaBackend`. The model
  is now just `-m` inside `backend_args` like any other llama-server
  argument; only `backend` remains required, and the supervisor still
  injects `--host`/`--port`/`--slot-save-path` after `backend_args`.
  `example/config.toml` (`backend_args = ["-m", "models/model.gguf"]`) and
  the README snippet/paragraph updated to match.
- **Status:** `make check` and format check pass. Verified `serve --help`
  no longer lists `--model`, the example config loads with `-m` in
  `backend_args` and no `model` attribute on `Config`, and re-ran both the
  direct `LlamaBackend` lifecycle check and the full `serve` from
  `example/` check with the new signature (`-m` via
  `backend_args`/`--backend-arg`): proxy `props`, chat, slot `.bin` in
  `example/store/`, Db row, SIGINT exit 0, both ports free. Dummy plugin
  installed ephemerally then uninstalled; test artifacts cleaned. Not
  committed.

## 2026-12-21 — Group backend settings under [backend] table

- **Decision:** backend settings move from flat top-level `backend` /
  `backend_args` keys into a `[backend]` TOML table (`path`, `args`), with
  a nested `BackendConfig` dataclass on `Config` mirroring the file.
  `load()` validates the table (must be a table, unknown subkeys rejected,
  `args` must be a list of strings), defaults `args` to `[]`, and folds the
  flat `--backend`/`--backend-arg` CLI overrides into the table; missing
  `backend.path` fails loud. `App.build` passes `config.backend.path` /
  `config.backend.args` to `LlamaBackend` (its signature is unchanged).
  The old flat spellings are now rejected (unknown key / must be a table),
  which costs nothing pre-release. `example/config.toml` and the README
  snippet (table last, so following keys stay top-level) updated.
- **Status:** `make check` and format check pass. Verified example config
  loads to `BackendConfig(...)`, all malformed shapes rejected (flat
  `backend_args`, string `backend`, unknown subkey, non-list/non-string
  `args`), partial table defaults `args=[]`, CLI overrides replace path
  and/or args independently, empty-dir `serve` fails with
  `backend.path is required`, and the full `serve` from `example/` check
  passes again (props, chat, slot `.bin`, Db row, SIGINT exit 0). Dummy
  plugin installed ephemerally then uninstalled; test artifacts cleaned.
  Not committed.

## 2026-12-21 — Named backend args: [backend.args] subtable of literal flags

- **Decision:** supersedes the raw `args` list inside `[backend]`. `args`
  is now a `[backend.args]` subtable whose keys are literal llama-server
  flags (quoted in TOML: `"-m"`, `"-np"`, `"--cache-reuse"`) — inferring
  the dash count from key length is wrong for multi-letter short flags
  (`-np`, `-ngl`, `-ctk`), which verification caught immediately. Values
  may be strings, numbers, booleans, or lists of them: `true` emits a bare
  flag, `false` omits it, a list repeats the flag per item, numbers are
  stringified. Keys are validated as flags (leading `-`/`--`, no `=`),
  values as scalar/list-of-scalar. `load()` expands the table in file
  order into the argv list `BackendConfig.args` carries, and raw
  `--backend-arg` CLI values append after the named flags as the escape
  hatch for anything the table cannot express (duplicates, positionals,
  `--flag=value`). `LlamaBackend`/`App` unchanged.
  `example/config.toml` and the README updated.
- **Status:** `make check` and format check pass. Verified expansion for
  every value kind against an expected argv (incl. `-np` staying
  single-dash, `false` omission, list repetition), rejections for
  list-form `args`/bare keys/triple-dash/`=` keys/nested-table values,
  raw CLI append order, and the full `serve` from `example/` with a real
  `[backend.args]` table (`-m`/`-c`/`-np`): proxy `props`, chat, slot
  `.bin` in `example/store/`, Db row, SIGINT exit 0, ports free. Dummy
  plugin installed ephemerally then uninstalled; test artifacts cleaned.
  Not committed.

## 2026-12-21 — Backend type specifier: required backend.type

- **Decision:** `[backend]` gains a required `type` specifier
  (`BackendConfig.type`), selecting the backend implementation at
  `App.build` time — following the `store_plugin` precedent where names
  are resolved at build, not validated in `load()`. Only `"llama"` exists
  today: build constructs `LlamaBackend` for it and raises
  `unknown backend type ...` otherwise. Missing `type` fails loud in
  `load()` (`backend.type is required`, checked before `backend.path`);
  `--backend-type` CLI override folds into the table like the other
  backend overrides. No entry-point backend plugins and no lifecycle
  methods on the `Backend` ABC yet — revisit if a second backend type
  appears.
- **Status:** `make check` and format check pass. Verified example config
  loads `type="llama"`, missing type/path errors, CLI type override,
  bogus type loads but `App.build` rejects it, empty-dir `serve` fails
  with `backend.type is required`, and the full `serve` check passes
  again. Dummy plugin installed ephemerally then uninstalled; test
  artifacts cleaned. Not committed.

## 2026-12-21 — Copy local-inference llama-server build into example/backends

- **Decision:** copied the whole `build/bin` (87M) from
  `/home/mhead/workstation/local-inference/llama.cpp` (commit `972d231`,
  build `b1-972d231`) into `example/backends/b1-972d231/`, named by
  `build_info` like a release. The `llama-server` binary is a 16K stub
  whose sibling `lib*.so` files it needs (`RUNPATH=$ORIGIN`), so the
  binary alone would not run standalone. `example/config.toml`
  `backend.path` now points at `backends/b1-972d231/llama-server`. The
  copy is covered by the existing `backends/*` gitignore rule. The model
  was not copied; `example` still needs a real `models/model.gguf` (or an
  edited `-m`) to serve chat.
- **Status:** verified the copy runs standalone: `--version` reports
  `0.4.1-dev (build 1, commit 972d231)`, `ldd` resolves all llama/ggml
  libs into the copy, and a direct `LlamaBackend` lifecycle run on a
  spare port (start/`props` showing build_info `b1-972d231`,
  tokenize, stop freeing the port) passes. Config change not committed.

## 2026-12-21 — Copy Qwen4 IQ2_XXS model into example/models/<model>/ folder

- **Decision:** copied both shards of Qwen4-35B-A3B UD-IQ2_XXS (23G:
  11,876,524,128 + 11,520,258,240 bytes) from
  `local-inference/qwen4-35b-a3b/UD-IQ2_XXS/` into
  `example/models/Qwen4-35B-A3B-UD-IQ2_XXS/`, keeping the shards together
  in their own per-model folder (mirroring the source layout and the
  `backends/<release>/` convention) with original shard filenames intact
  so the split-GGUF loader finds part 2 from part 1. No mmproj: the live
  launch passes none. `example/config.toml` `-m` points at shard 1 inside
  the folder; `example/.gitignore` gains `models/*` (with `!.gitkeep`),
  covering the shards. Supersedes the "model was not copied" note above.
- **Status:** shard byte sizes match source exactly; config loads and
  resolves to the copied shard 1. **Load-bearing incompatibility found:**
  the copied `b1-972d231` backend cannot load this model (`unknown
  pre-tokenizer type: 'qwen4'`, `LlamaBackend.start()` raises
  `llama-server exited with code 1`) — the live `:8081` server runs the
  separate `llama-qwen4` fork build (commit `72a780e`). Swapping the
  copied backend for that fork build is the pending decision. Not
  committed.

## 2026-12-21 — End-to-end caching test (fork backend, copied Qwen4 shards)

- **Finding:** tested the full loop through the supervisor on spare ports
  (18080 proxy / 18081 backend, fork binary `llama-qwen4` because the
  copied `b1-972d231` build cannot load Qwen4, model = copied shards via
  shard 1 only, `-c 4096 -np 1 --jinja`, CPU). Cold chat (398 prompt
  tokens): `cache_n=0`, `prompt_n=398`, `prompt_ms=11868`, wall 12.6s.
  Idle drainer saved: Db row with 398-token prefix,
  `meta={"build_info":"b1-72a780e","plugin":"dummy"}`, slot file
  208,765,016 bytes in the store dir. After erasing backend slot 0
  (`n_erased=401`) directly, an identical repeat hit the cache:
  `cache_n=394`, `prompt_n=4`, `prompt_ms=395`, wall 1.1s, and the server
  log shows `restored 2 context checkpoint(s)` from the slot file. An
  extension request (same prompt + one extra sentence) reused only
  `cache_n=24` of 406 (`prompt_n=382`, `prompt_ms=6149`, wall 6.7s).
  Caveat: this test backend did not pass `--ctx-checkpoints 0` (server
  default 32), unlike the live `run.sh` launch, and the identical-prompt
  reuse went through the restored checkpoints — under checkpoints-off
  the earlier Dec test saw full reprocessing, so this does not by itself
  prove reuse under the live configuration. Driver SIGINT exit 0, both
  test ports freed, dummy plugin uninstalled, test artifacts removed.
  **Side effect:** the live `:8081` llama-server was found no longer
  running after the test (no OOM line in the kernel journal; cause
  undetermined — 14GiB RAM with two 35B instances generating is a
  plausible pressure path, as is an external stop). It was not restarted.
  Not committed.


## 2026-12-22 — Split running and API out of LlamaBackend

- **Decision:** `LlamaBackend` now composes `LlamaApi` (upstream URL; `handle`,
  `apply_template`, `tokenize`, `props`, `save`, `restore`) and `LlamaProcess`
  (executable, args, slot-save-path, upstream; `spawn`, `stop`, `supervise`).
  Both live in `backend/llama.py`; `LlamaBackend` keeps the same constructor
  and one-line delegating methods so `App`, `Store`, `LlamaInterceptor` and
  `Proxy` are unchanged. `start()` orchestrates: `spawn()` then poll
  `api.props()` until ready (process class stays HTTP-unaware).
- **Rationale:** process ownership and HTTP client concerns were mixed in one
  class; composition separates them while preserving the facade.
- **Status:** implemented and verified with the 0.5B coder model (start /
  props / tokenize / apply_template / stop, early-exit RuntimeError,
  supervise kill detection); uncommitted.

## 2026-12-22 — Split llama backend into package

- **Decision:** `backend/llama.py` replaced by package `backend/llama/`:
  `api.py` (`LlamaApi`, `LlamaBackendRequest`/`Response`, forwarding
  helpers), `process.py` (`LlamaProcess`), `backend.py` (`LlamaBackend`
  composition), `__init__.py` re-exporting them. Existing imports
  (`from .backend.llama import LlamaBackend` etc.) unchanged.
- **Status:** verified imports, ruff, and real 0.5B server start/props/
  tokenize/stop; uncommitted.

## 2026-12-22 — Readiness via /health instead of /props

- **Decision:** `LlamaApi.health()` (`GET /health`) replaces `props()` as
  the `LlamaBackend.start()` readiness probe (`props()` remains for
  `build_info` in the drainer's `SlotMeta`). Stock `/health` returns 503
  while loading and 200 once ready.
- **Status:** verified start/stop and early-exit against 0.5B model;
  uncommitted.

## 2026-12-22 — LlamaProcessInfo struct on LlamaProcess

- **Decision:** `LlamaProcessInfo(total_slots: int, build_info: str)` lives
  in `backend/llama/process.py` and is stored on `LlamaProcess.info`,
  populated once in `LlamaBackend.start()` from `GET /props` after `/health`
  readiness. Store drainer now reads `backend.process.info.build_info`
  instead of calling `props()` on every save.
- **Status:** verified with 0.5B model (`total_slots=1`,
  `build_info='b1-972d231'`), ruff + ty pass; uncommitted.

## 2026-12-22 — Drop impossible-state guard for process info

- **Decision:** `LlamaProcess.info` is declared non-optional and set in
  `start()`; removed the unreachable `info is None` runtime check from the
  store drainer (drainer starts only after backend start populates it).
- **Status:** ruff + ty pass; uncommitted.

## 2026-12-22 — SlotManager placeholder type

- **Decision:** added `backend/llama/slots.py` with empty `SlotManager`
  type, re-exported from `backend/llama/__init__.py`.
- **Status:** ruff + ty pass; uncommitted.

- **Follow-up:** `SlotManager` is a dataclass with `total_slots: int`.

- **Follow-up:** `LlamaBackend.slots: SlotManager` is created in
  `start()` after `/props` (`total_slots`).

## 2026-12-23 — SlotManager contract (signatures only)

- **Decision:** `SlotManager(total_slots: int)` selects/pins a slot per
  request and returns `SlotSelection(slot: int, warm: bool)`. `warm=True`
  when the longest non-empty tracked token prefix among all slots covers
  the request prefix and that slot is idle; if the warmest slot is busy
  (or no match exists) `select` returns an idle free slot (empty first,
  then LRU) with `warm=False`. `SlotManager` never touches restore/Db.
  Busy/idle is self-marked (`select` marks busy, `release` marks idle);
  `update` records a slot's last prompt tokens. No generated tokens
  tracked, no persistence across restarts.
- **Status:** signatures/types only added in `backend/llama/slots.py`;
  selection/wiring not implemented; ruff + ty pass; uncommitted.

## 2026-12-23 — SlotManager implemented; pinned chat requests with failure clear

- **Decision:** `SlotManager` now keeps per-slot tracked prompt tokens, busy
  state, and LRU timestamp in memory (no persistence; reset on backend
  start). `select(tokens)` picks the longest non-empty tracked prefix
  matching an idle slot (`warm=True`), otherwise an idle free slot
  (empty first, then LRU) with `warm=False`; if the warmest match is busy
  it returns a free slot with `warm=False`; if all slots are busy it waits
  for a release. `select` marks the slot busy without recording tokens.
  `update(slot, tokens)` records prompt tokens after processing; passing
  `[]` clears them. `release(slot)` marks idle and wakes waiters.
- **Wiring:** `LlamaInterceptor.handle_chat_completions` selects a slot,
  pins `id_slot` in the forwarded body, restores from store only when not
  warm, and clears/releases the slot if setup fails or is cancelled.
  `LlamaProxy._handle_chat_completions` calls
  `finish_chat_completions(success=...)`: success (HTTP < 400) records the
  prompt tokens and releases; exceptions/cancellations and HTTP >= 400
  clear the tracked tokens (slot treated empty/cold) and release.
- **Status:** ruff, ty, and inline checks of selection/warm/LRU/waiting,
  interceptor pin/cold/warm/failure-clear, and proxy exception/error/success
  lifecycle pass; uncommitted.

## 2026-12-23 — Drop error handling for now

- **Supersedes:** failure/cancellation and HTTP >= 400 clearing/release paths
  added earlier this day. `LlamaInterceptor.handle_chat_completions` now
  directly restores when not warm and returns; `finish_chat_completions()` has
  no success flag and always records prompt tokens and releases after the
  response hook. No try/except failure handling in interceptor/proxy for now.
- **Status:** ruff, ty, format, and happy-path warm/cold pinning check pass;
  uncommitted.

- **Follow-up:** merged `finish_chat_completions` into
  `handle_chat_completions_response`; proxy now calls the response hook once,
  which enqueues the save and records/releases the pinned slot.

- **Follow-up:** removed the `can_read_body` early return and made
  `InterceptedRequest.body`/`slot`/`tokens`/`processors` non-optional; dropped
  the `intercepted.body`/`intercepted.slot` guards in the response hook.

## 2026-12-23 — Response hook uses pinned slot directly

- **Decision:** `ReportSlot` and forced `verbose: true`/`StripVerbose` were
  only needed to learn the server-chosen slot. With `id_slot` pinned before
  forwarding, `InterceptedRequest` is now `(body, slot, tokens)` and
  `handle_chat_completions_response(intercepted)` directly enqueues
  `SaveRequest(intercepted.slot, intercepted.tokens)` and records/releases
  the slot without re-calling apply-template/tokenize or inspecting the
  response. Removed unused `ReportSlot`/`StripVerbose` classes and proxy
  reporters dict.
- **Status:** ruff/ty/format and inline pinned-flow check pass; uncommitted.

- **Follow-up:** keep `ReportSlot`/`StripVerbose` and response-processor
  machinery intact; only the interceptor/proxy wiring is removed.

- **Follow-up:** restore `InterceptedRequest.processors: tuple[ResponseProcessor, ...] = ()`
  and proxy's pass-through to `LlamaBackendRequest`; processors stay empty
  because ReportSlot/StripVerbose are not wired.

- **Follow-up:** restored proxy `reporters` collection and full
  `handle_chat_completions_response(request, intercepted, response, reporters)`
  signature; interceptor still leaves `processors` empty, and response hook
  uses pinned `intercepted.slot`/`tokens`.

## 2026-12-23 — Example backend switched to Qwen4 fork and real-server test

- **Decision:** `example/backends/b1-72a780e/` now holds a copy of the
  `llama-qwen4` fork `build/bin` tree (RUNPATH `$ORIGIN`, standalone libs);
  `example/config.toml` points at it and sets `"-c" = 4096`, `"-np" = 1`,
  `"--jinja" = true` alongside `"-m"`. Old `b1-972d231` remains but is unused
  (cannot load the Qwen4 pre-tokenizer). Dummy store plugin was supplied via a
  temp entry-point dist-info on `PYTHONPATH`, not installed into the venv.
- **Verified from `example/` through the real pinned supervisor:** cold chat
  (398 prompt tokens) succeeded (`cache_n=0`, 22.7 s); drainer saved a ~200 MiB
  slot file and Db row (`398` tokens,
  `{"build_info":"b1-72a780e","plugin":"dummy"}`). Identical follow-up selected
  the same slot warm without any `load_slot_ch` restore (`cache_n=394`,
  `prompt_n=4`, 0.9 s). After supervisor restart + new llama-server, same
  request restored the saved slot (`load_slot_ch ... restored 2 context
  checkpoint(s)`, `cache_n=394`, `prompt_n=4`, 2.1 s). Both supervisors exited
  0 and freed ports 18080/8081; test Db/slot files removed.

## 2026-12-23 — Built-in plugins bundled with the host install

- **Decision:** `built-in-plugins/stores/dummy` and
  `built-in-plugins/clients/open-code` are uv workspace members declared as
  host dependencies (`dummy-store`, `open-code` in `pyproject.toml`
  `dependencies`, resolved through `[tool.uv.sources] workspace = true`).
  `uv sync` and `uv tool install llama-prefix-cache` install them together with
  the host; no separate plugin install. `plugin.py` stays entry-points only and
  `src/` is unchanged. Supersedes the "installed independently" clause from
  the 2026-12-10 built-in-plugins layout entries for these two leaves.
  `qwen4_store` remains unpackaged for later.
- **Rationale:** built-ins should work out of the box on the default install
  without dragging heavy optional plugin deps (`zstandard`, compiled chunker)
  into the host wheel; workspace leaf distributions bundle the pure-Python
  built-ins while keeping them discoverable via the same entry-point path as
  third-party plugins.
- **Status:** `uv lock`/`uv sync` pass; `discover()` finds `dummy` and
  `open-code`; built wheel metadata requires both distributions.

- **Follow-up:** replaced the `[tool.uv.workspace]` member list and
  `workspace = true` sources with two path sources (`editable = true`) under
  `[tool.uv.sources]`. Same automatic install of `dummy-store` and `open-code`;
  smaller config in `pyproject.toml`.

## 2026-12-23 — Test folder port matched to pi

- **Decision:** `/home/mhead/workstation/llama-prefix-cache-test/config.toml` proxy `port` changed from `18080` to `8082` to match pi's `qwen-local` provider `baseUrl` (`http://127.0.0.1:8082/v1`); backend internal port remains `8081`.
- **Status:** config verified to load with port `8082`.

## 2026-12-23 — Added `reset` command

- **Decision:** `llama-prefix-cache reset` deletes the configured SQLite database (`db` plus `-journal`/`-wal`/`-shm` sidecars) and clears slot files/directories under the configured store `path` while keeping `.gitkeep`. Supports `--config`, `--path`, and `--db` overrides like `serve`.
- **Status:** CLI, README, ruff/ty/format checks pass; verified in a temp directory that db sidecars, slot files, and nested store entries are removed while `.gitkeep` stays. Uncommitted.

## 2026-12-23 — Test command switched off stale uvx cache

- **Decision:** Local test folder command changed from `uvx --from /home/mhead/workstation/llama-prefix-cache ...` to `uv run --project /home/mhead/workstation/llama-prefix-cache llama-prefix-cache ...`. `uvx --from` reused a cached host wheel with unchanged version `0.1.0`, so it still ran the CLI from before the `reset` subcommand existed (`invalid choice: 'reset'`); `uv run --project` uses the editable repo environment and preserves the caller's cwd for relative config/db/store paths.
- **Status:** updated `AGENTS.md`; verified `reset` from the test folder removed `cache.db` and the saved slot file while keeping `store/.gitkeep`. Uncommitted.

## 2026-12-23 — OpenCode end-to-end test

- **Decision:** `/home/mhead/workstation/llama-prefix-cache-test/config.toml` backend `"-c"` raised from `4096` to `16384` because actual OpenCode chat requests are ~6821 prompt tokens and were rejected with 400 before any cache work.
- **Status:** tested `opencode run --model qwen-local/qwen4-35b-a3b-2bit` against the supervisor at `127.0.0.1:8082`. Cold run returned `hello-from-opencode` in 94s (`input=6821`, cached 0), saved 440 MiB slot file + Db rows. Next run hit cache in 7s (`cache.read=6817`, `input=4`). After full supervisor + llama-server restart with store/Db preserved, run restored slot from disk (`load_slot_ch restored 3 context checkpoint(s)`) and completed in 23s (`cache.read=6817`, `input=4`). Observed known drainer batching: OpenCode emits two chat requests per run (title ~480 tokens + main ~6821 tokens), both saves landed after both completed and files were indexed under their queued token lists; exact-prefix save discipline remains pending. Config edit outside repo; supervisor left running detached on 8082.

## 2026-12-24 — OpenCode rerun against test setup

- **Status:** reset test folder, then ran `opencode --standalone run --format json --model qwen-local/qwen4-35b-a3b-2bit "Reply with exactly: hi"` in `/home/mhead/workstation/llama-prefix-cache-test`. Cold run 180s (`input=6818`, cache read 0; title 477 tokens + main 6818 tokens; prompt eval 124s for main at ~55 tok/s). Immediate second run 29s (main `input=4`, `cache.read=6814`; both requests restored their saved slot files). After supervisor + llama-server restart, third run 55s (main `input=4`, `cache.read=6814`; title restore did not match and reprocessed all 477 tokens in 39s). Each run still saved two 440 MiB slot files; each pair was byte-identical and both Db rows pointed to the same final slot state (`n_text_tokens=6832`), confirming the pending exact-prefix save race. Store grew to 6 files / 2.5 GiB; test supervisor left running on 8082.

## 2026-12-24 — Test backend switched to two slots

- **Decision:** test folder `config.toml` changed from `-c 16384 -np 1` to `-c 32768 -np 2`, keeping 16384 context per slot while letting title and main requests occupy separate slots.
- **Status:** config edited only; running supervisor still on old args until restarted.

## 2026-12-24 — Per-slot save ownership fixes slot-overwrite race

- **Decision:** response hook now updates the slot tokens and enqueues `SaveRequest` without releasing the slot. The drainer owns the busy slot until `backend.save` and store/Db bookkeeping finish, then releases it in `finally`. `Store.drain_save_requests()` no longer waits on `proxy.idle`; this supersedes the idle-gated drain behavior and the prior "no save while another request is handled" rule. Saves may overlap with requests on other slots, but a slot being saved cannot be selected or overwritten.
- **Rationale:** the queued `SaveRequest` only carried a slot id, while the response hook released the slot immediately; another request could overwrite the slot before the background save ran, labeling one request's tokens with another request's KV state. A request waiting for a slot reserved for saving also kept the proxy non-idle, so waiting on `idle` would deadlock. Exact-prefix save discipline (re-prefill/trim and `n_saved` validation) remains deferred.
- **Status:** ruff check, ruff format check, and ty pass; inline asyncio check verified a waiting request cannot select the slot until the save completes and the Db row is written only after `backend.save`. No model test started; uncommitted.

## 2026-12-24 — OpenCode test after save-ownership fix and two-slot config

- **Decision:** keep per-slot save ownership and test with `/home/mhead/workstation/llama-prefix-cache-test/config.toml` at `-c 32768 -np 2`; exact-prefix discipline still deferred.
- **Status:** reset cache, restarted supervisor (log `/tmp/opencode/lpc-run3.log`, then `/tmp/opencode/lpc-run4.log` after restart). `/props` reported `total_slots=2`, slot `n_ctx=16384`. Cold run 194s (`input=6818`, cache 0): title (477 tokens on slot 0) and main (6818 tokens on slot 1) ran concurrently; main completed first, OpenCode closed the title connection, and title was cancelled before saving, leaving only main's Db row/file. Immediate warm run 30s (`input=4`, `cache.read=6814`); slot 0 remained busy from the cancelled title request, so both title and main used slot 1; title processed 477 tokens, saved its own 203 MB file, then main restored from the original main file and saved a new 420 MB file. Race fix confirmed: title and main Db rows point to distinct non-identical files. After supervisor + backend restart, fresh slots restored title (`de9180...`, 477 tokens) and main (`5f845b...`, 6818 tokens) from disk and the run completed in 14s (`input=4`, `cache.read=6814`); title was again cancelled when main finished and left slot 0 busy. Error/cancel slot cleanup remains deferred; exact-prefix saves still grow the store by one main file per run.

## 2026-12-24 — Cancellation/error cleanup releases owned slots

- **Decision:** `LlamaInterceptor.handle_chat_completions` clears (`slots.update(slot, [])`) and releases the selected slot if pinning/restore raises or is cancelled. `LlamaProxy._handle_chat_completions` does the same after an `InterceptedRequest` exists if `backend.handle` or the response hook raises/cancels. The response hook now uses `save_requests.put_nowait` so handing ownership to the drainer has no `await` cancellation window; the drainer releases after saving in its `finally`. HTTP >= 400 semantics remain deferred.
- **Rationale:** a client cancellation (for example OpenCode closing the title request when main finishes first) previously bypassed the response hook, leaving the slot busy forever with stale tracked tokens.
- **Status:** ruff, format, and ty pass; inline cancellation checks verified a cancelled restore and a cancelled backend handle each clear tokens and release the slot for immediate selection. No model test/restart performed; uncommitted.

## 2026-12-24 — Centralised slot ownership in SlotLease

- **Decision:** replaced `SlotSelection` with a stateful `SlotLease` returned by `SlotManager.select()`. Raw `SlotManager.update`/`release` are private; only the lease mutates the slot: `handoff()` records request tokens and transfers ownership to the save queue, `discard()` clears tokens and releases on failed/cancelled requests, and `release()` releases after the drainer finishes saving. `SlotLease` is a context manager whose exit discards an un-handed-off lease. Removed `SaveRequest`; `Store.enqueue_save(lease)` handoffs and enqueues the lease with `put_nowait`, and the drainer releases it in `finally`. `InterceptedRequest` carries the lease instead of separate slot/tokens fields; proxy wraps backend handling and response hook in `with intercepted.lease:`.
- **Rationale:** slot busy/tokens/cleanup transitions were spread across interceptor, proxy, and drainer; the lease makes ownership one object with explicit transitions and automatic cleanup.
- **Status:** ruff, format, and ty pass; inline checks verified handoff keeps the slot busy through save and writes the Db row before release, restore cancellation discards the lease, and backend-handle cancellation discards via the proxy context manager. No model restart/test performed; uncommitted.

## 2026-12-24 — Store decoupled from backend and slot lease

- **Decision:** removed backend/lease imports from `store.py` entirely. `Store(plugin, db)` now only exposes `restore(tokens) -> filename | None` (Db lookup + plugin restore) and `save(tokens, filename, build_info)` (plugin save + Db put). The backend `restore` call and the save queue/drainer moved into `LlamaInterceptor`, which already coordinates request/slot flow; `App` constructs `Store(plugin, db)`, `LlamaInterceptor(backend, store)`, and starts `interceptor.drain_save_requests()`.
- **Rationale:** avoids circular/type-only backend imports and protocol boilerplate; storage stays a pure plugin/Db layer while interceptor owns slot lease and save coordination.
- **Status:** ruff, format, and ty pass; inline checks verified slot stays busy through save, Db written before release, warm reuse after save, and lease discard on restore/backend cancellation. Uncommitted.

## 2026-12-24 — Interceptor imports LlamaBackend normally

- **Decision:** removed the `TYPE_CHECKING` guard for `LlamaBackend` in `interceptor/interceptor.py` and imported it normally; there is no circular import.
- **Rationale:** the symbol is used only in an annotation, but guarding it misleadingly suggests a cycle; normal import works in every module import order.
- **Status:** ruff, format, ty, and fresh imports of interceptor/backend/api/app/store in separate processes pass; uncommitted.

## 2026-12-24 — Failure cleanup centralized in response hook

- **Decision:** `handle_chat_completions_response` now accepts `response: web.StreamResponse | None`; `None` is the failure/cancellation signal and clears tracked tokens + releases the slot there. Success still updates tokens and queues the save for drainer-owned release. `LlamaProxy._handle_chat_completions` calls the hook with `None` on exception/cancellation instead of touching `slots` directly. Acquisition failure during restore cleanup remains local to `handle_chat_completions`.
- **Rationale:** keep slot release decisions in the interceptor rather than splitting them across proxy and interceptor.
- **Status:** ruff, format, ty pass; inline checks verified restore cancellation, backend cancellation via proxy, and successful save handoff; uncommitted.

## 2026-12-24 — Pass actual exception to response hook

- **Decision:** supersedes treating `response=None` as the failure signal. `handle_chat_completions_response` now takes `exception: BaseException | None = None`; failure cleanup is selected by `exception is not None`, and `LlamaProxy` catches `BaseException as exception` and passes that object to the hook before re-raising.
- **Status:** ruff, format, ty pass; inline check confirmed the exact `CancelledError` instance reaches the hook and the slot is released; uncommitted.

## 2026-12-24 — OpenCode test after cancellation cleanup

- **Decision:** verify the two-slot config and centralized failure cleanup with OpenCode; exact-prefix save discipline still deferred.
- **Status:** reset cache, ran updated supervisor (log `/tmp/opencode/lpc-run5.log`, then `/tmp/opencode/lpc-run6.log` after restart). Cold run 102s (`input=6818`, cache 0): title used slot 0, main used slot 1; main finished and saved `a71e9d...`, OpenCode cancelled title, cleanup released slot 0. Immediate warm run 6s (`input=4`, `cache.read=6814`): title was selected on slot 0 again (proving cancelled title did not leak it) and main selected slot 1 warm (no restore, 4 prompt tokens); main saved `b03d86...`, title was cancelled again and its slot released. After supervisor + backend restart, run completed in 12s (`input=4`, `cache.read=6814`): main restored slot 1 from `b03d86...` (4 prompt tokens), title used slot 0 and was cancelled on main completion. Race fix remains intact; title never finishes before OpenCode exits with two slots, so only main gets saved, and old main files remain orphaned until exact-prefix save/pruning work.

## 2026-12-24 — Client protocol gains should_rewrite_prompt and renames process

- **Decision:** `Client` declares `def should_rewrite_prompt(self, prompt: str) -> bool` and renames `async process(prompt: str) -> str` to `async rewrite_prompt(prompt: str) -> str`; signatures only, no implementations.
- **Rationale:** explicit request to expose a predicate for whether a prompt should be rewritten alongside the renamed rewrite operation.
- **Status:** ruff, format, and ty pass; uncommitted.

## 2026-12-24 — Drop Protocol/runtime_checkable from plugin bases

- **Decision:** `Plugin` is a plain class with `NAME: str`; `Client(Plugin)` is a plain class; `StorePlugin(Plugin, ABC)` stays ABC. Removed `Protocol` from `client.py`/`plugin.py` and removed `@runtime_checkable`; simplified `_check` to direct `issubclass` and dropped the `TypeError` MRO fallback. `Client` method bodies use `raise NotImplementedError` because `ty` rejects ellipsis stub bodies with non-None returns in a concrete class.
- **Rationale:** loader always required nominal subclasses; Protocol's data-member `issubclass` limitation forced the workaround, and no runtime structural checks were used.
- **Status:** ruff, format, and ty pass; discovery still finds `dummy` and `open-code`, nominal subclass checks accept each kind, cross-kind/duck classes and non-classes are rejected; uncommitted.

## 2026-12-24 — Client methods marked abstract

- **Decision:** `Client(Plugin, ABC)` declares `should_rewrite_prompt` and `rewrite_prompt` as `@abstractmethod` with `...` bodies. `GenericClient` and `OpenCodeClient` are now abstract until they implement both methods; entry-point discovery still finds them because `_check` only tests subclassing.
- **Rationale:** explicit request to mark the client contract methods abstract after dropping Protocol.
- **Status:** ruff, format, and ty pass; `Client.__abstractmethods__` is `{should_rewrite_prompt, rewrite_prompt}`, GenericClient/OpenCodeClient report abstract, discovery still returns both plugins; uncommitted.

## 2026-12-24 — Rename should_rewrite_prompt to is_the_client

- **Decision:** `Client.should_rewrite_prompt(prompt: str) -> bool` is renamed to `is_the_client(prompt: str) -> bool`; it remains abstract and keeps its prompt/return signature.
- **Rationale:** explicit rename request.
- **Status:** ruff, format, and ty pass; Client abstract methods are `is_the_client` and `rewrite_prompt`; uncommitted.

## 2026-12-24 — is_the_client takes a web.Request

- **Decision:** `Client.is_the_client(self, request: web.Request) -> bool` takes the incoming aiohttp request rather than a prompt; supersedes the prior signature in the entry above.
- **Rationale:** client identity is declared by the request (headers such as OpenCode's), not by prompt text.
- **Status:** ruff, format, and ty pass; signature verified as `(self, request: web.Request) -> bool`; uncommitted.

## 2026-12-24 — Plugin is abstract with abstract NAME property

- **Decision:** `Plugin(ABC)` declares `NAME` as an abstract read-only property; concrete plugins still satisfy it by assigning the `NAME = "..."` class constant (which overrides the property). `Plugin()` can no longer be instantiated.
- **Rationale:** explicit request to make the shared plugin base abstract.
- **Status:** ruff, format, and ty pass; inspect confirms `Plugin`, `Client`, `StorePlugin`, `GenericClient`, and `OpenCodeClient` are abstract while `DummyStorePlugin` and `RungStorePlugin` are concrete; discovery and dummy store instantiation/NAME work; uncommitted.

## 2026-12-24 — OpenCodeClient implements Client contract

- **Decision:** `OpenCodeClient.is_the_client` returns whether `request.headers` contains `x-opencode-client`; `rewrite_prompt` returns the original prompt unchanged.
- **Rationale:** explicit request; OpenCode sends `x-opencode-client: cli` on `/v1/chat/completions` requests (verified from captured request).
- **Status:** ruff, format, and ty pass on src and open-code plugin; `OpenCodeClient` is concrete, header check and identity rewrite verified; uncommitted.

## 2026-12-24 — Interceptor applies matching client prompt rewrite

- **Decision:** `LlamaInterceptor` now receives the configured `clients` mapping from `App.build`. In `handle_chat_completions`, after `apply_template(body)` it iterates registered clients, calls `is_the_client(request)` on each, and replaces the rendered prompt with `await client.rewrite_prompt(prompt)` for the first match before tokenizing; identity/no match leaves the rendered prompt untouched.
- **Rationale:** explicit request to dispatch incoming requests to a registered client harness and let it rewrite the prompt.
- **Status:** ruff, format, and ty pass; inline check verified a matching fake client rewrites the prompt before tokenize, while no clients or a non-matching request leaves it unchanged. Rewritten prompt currently affects tokenization only; upstream chat body still carries original messages. Uncommitted.

## 2026-12-24 — Verified client dispatch with real OpenCode request

- **Status:** started test supervisor from `/home/mhead/workstation/llama-prefix-cache-test` with `--client-plugin open-code` (PID 19934, log `/tmp/opencode/lpc-client-check.log`). OpenCode request completed RC=0 with `input=4`, `cache.read=6814`; main restored `6876d...` (4 prompt tokens) and saved `5acbdf...`, confirming interceptor accepted the registered client and request path works. Title cancellation still logs `ClientConnectionResetError` as before. Server left running on 8082.

## 2026-12-25 — Enable one-minute backend idle sleep in configs

- **Decision:** add `"--sleep-idle-seconds" = 60` to `[backend.args]` in `example/config.toml` and the local test copy `/home/mhead/workstation/llama-prefix-cache-test/config.toml`.
- **Rationale:** explicit request; llama-server default is `-1` (disabled).
- **Status:** config loads and expands the flag/argument as expected; lint passes; repo config change uncommitted. Note: `SlotManager` still tracks warm slot tokens across backend sleep without detecting that llama-server destroyed its contexts, so a post-sleep warm hit may skip restore until that is handled.

## 2026-12-25 — Generic llama SSE events replace separate sleep tracking

- **Decision:** no sleep tracker/timeout deadline/`/props` polling. `LlamaEventStream` listens to `GET /models/sse`, parses `data:` JSON frames generically, reconnects on EOF/errors, and dispatches raw events plus connection-state changes to subscribers. `LlamaBackend` starts/stops it; `App.build` wires the interceptor handlers.
- **Implementation:** `LlamaInterceptor` invalidates on `status_change` statuses `sleeping`, `loading`, `unloaded` and on stream connect/disconnect, calling `SlotManager.clear()` and `Store.cancel_save_requests()`. `SlotManager.clear()` drops remembered tokens only (keeps `busy`/`last_used`). `Store.cancel_save_requests()` bumps a generation, drains queued save requests, and releases their slots; `drain_save_requests()` discards an active save result if the generation changed after `backend.save()`.
- **Rationale:** keep backend transport generic while the interceptor coordinates component invalidation; disconnect/reconnect invalidation covers events missed while the stream was down.
- **Status:** ruff check/format and ty pass. Inline verification covered SSE frame parsing/reconnect callbacks against a local aiohttp stream, slot/store cancellation and generation skip, and App/interceptor wiring; uncommitted.

## 2026-12-25 — Interceptor registers its own backend subscriptions

- **Decision:** moved `backend.events.subscribe(...)` and `subscribe_connection(...)` from `App.build` into `LlamaInterceptor.__init__`.
- **Rationale:** the interceptor owns both handlers and already holds the backend reference; App only constructs the components.
- **Status:** ruff check/format, ty, and inline App wiring check pass; uncommitted.

## 2026-12-25 — Save cancellation only drops queued requests

- **Decision:** supersedes the generation-counter behavior for active saves. Removed `Store._generation` and the post-`backend.save()` staleness check; `cancel_save_requests()` now only drains the queue, calls `task_done()`, and releases those queued slots. A save already in flight completes normally.
- **Rationale:** explicit request to simplify cancellation for now.
- **Status:** ruff check/format, ty, and inline queue-drain check pass; uncommitted.

## 2026-12-25 — End-to-end SSE sleep/wake test

- **Test:** in-process supervisor against the real `b1-72a780e` backend and Qwen4 model with `--sleep-idle-seconds 5`, temporary store/db, and `-ngl 0`.
- **Observed:** initial `status_change loaded`; first chat saved a slot and DB row; `status_change sleeping` arrived, interceptor invalidated with both slot tokens cleared, no restore was called on sleep, and the save queue was empty; second identical chat produced `loading` events then `loaded`, called `store.restore` successfully, and llama logged restoring the slot with cached prompt tokens 19.
- **Note:** the same test with the test config's default GPU offload failed on wake inside llama-server (`cudaMalloc failed: out of memory` allocating 640 MiB KV buffer after sleep). This is a backend wake/reload behavior on the 4 GiB GPU, unrelated to the supervisor event handling; the CPU-only (`-ngl 0`) run verified the supervisor path end-to-end. Also ran inline queue-drain check for the simplified `cancel_save_requests()` and SSE parser/reconnect check; all temp dirs cleaned up.

## 2026-12-25 — Supervisor idle kill and request wake

- **Decision:** added top-level `kill_idle_seconds` (default `0`, disabled) and CLI `--kill-idle-seconds`. When positive, the supervisor stops llama-server after that much time with no proxy requests or store saves, and `LlamaBackend.ensure_started()` respawns and health-checks it on the next backend call (waking through `apply-template` before slot selection for chat requests). Llama's own `--sleep-idle-seconds` mechanism and SSE invalidation are unchanged.
- **Implementation:** shared `Activity` tracker covers proxy requests and queued/in-flight saves; idle task waits on activity events, then calls `LlamaBackend.stop_if(activity.is_idle)` so the idle check and stop are serialized under the backend lifecycle lock. Startup/wake are single-flight under the same lock; `LlamaBackend` watches the current subprocess and only reports unexpected exits as fatal. Stop cancels the event stream, terminates the process, and clears remembered slots; wake creates a fresh `SlotManager` and restarts the event stream.
- **Rationale:** separate supervisor-level process lifecycle from llama's sleep; activity tracking guarantees an idle kill never interrupts an in-flight request or queued/running save, and lock-serialized wake/stop avoids killing a newly woken backend.
- **Status:** ruff check/format and ty pass. Verified with real `b1-72a780e` backend (`-ngl 0`, temp store/db): backend killed after 2s idle, `/health` request respawned a new llama-server PID, idle kill repeated after the woken request, and a two-request chat test restored the saved slot after respawn (`cached_tokens` 24). Updated `example/config.toml` and `/home/mhead/workstation/llama-prefix-cache-test/config.toml` to `kill_idle_seconds = 60`; uncommitted.

## 2026-12-25 — Simplify supervisor idle kill

- **Decision:** supersedes the watcher/fatal-event and dual-event `Activity` machinery in the prior entry. `Activity` is now just an active count plus last-activity timestamp; the idle task sleeps until the timeout deadline and calls `LlamaBackend.stop_if(activity.is_idle)`. Removed the fatal error event, per-process watcher tasks, `LlamaBackend.supervise()`, and the App supervision task. A dead backend is restarted on the next request by `ensure_started()`.
- **Implementation:** the lifecycle lock, injected `kill_idle_seconds`/`--kill-idle-seconds`, slot clear on stop, and wake on backend calls remain. `ensure_started()` stops any stale process before spawning.
- **Status:** ruff check/format and ty pass; real-backend check confirmed initial start, idle kill, wake on `/health`, and repeated idle kill. Uncommitted.

## 2026-12-26 — Hibernate fan-out stubs

- **Decision:** `App.hibernate` awaits `backend`, `proxy`, `interceptor`, and `store` hibernate methods, each currently a signature-only stub; `Proxy` declares `hibernate` abstract and `LlamaProxy` implements the stub.
- **Rationale:** keep hibernation orchestration in `App` while each component gains its own hook to fill in later.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — LlamaBackend hibernate teardown

- **Decision:** `LlamaBackend.hibernate()` stops the event stream, stops the backend process, and clears remembered slots; serialization/idempotence stays in root `App.hibernate`.
- **Rationale:** backend owns only local teardown while the root orchestration coordinates lifecycle.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Expected hibernate exits in supervisor

- **Decision:** `LlamaBackend` marks `_hibernating` and clears a `_running` event before hibernate shutdown; `supervise()` ignores the resulting expected `RuntimeError`, then waits on `_running` and re-arms for the next `start()`. Unexpected process exits still raise `RuntimeError`.
- **Rationale:** intentional hibernate must not crash the app's `TaskGroup`, while unexpected exits stay fatal and supervision resumes after wake without a separate task.
- **Status:** ruff check/format and ty pass; inline check verified expected hibernate exit keeps supervision alive, then a second process exit raises and wake re-arms supervision. Uncommitted.

## 2026-12-26 — App.hibernate calls only backend and store

- **Decision:** removed `proxy.hibernate()` and `interceptor.hibernate()` calls from `App.hibernate`; proxy needs no hibernation notice and interceptor is not part of the root hibernate fan-out.
- **Rationale:** explicit request; keep root hibernate focused on components that need teardown work.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Remove proxy and interceptor hibernate methods

- **Decision:** removed the now-unused `hibernate` methods from `Proxy`, `LlamaProxy`, and `LlamaInterceptor`; `App.hibernate` now calls only `backend.hibernate()` and `store.hibernate()`.
- **Rationale:** explicit request to remove the functions too, not just the fan-out calls.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Store hibernate cancels queued saves

- **Decision:** `Store.hibernate()` calls `cancel_save_requests()`, draining queued saves and releasing their slots; in-flight save handling deferred.
- **Rationale:** queued saves cannot run after the backend process is hibernated.
- **Status:** ruff check/format and ty pass; inline check confirmed queue drain and slot release. Uncommitted.

## 2026-12-26 — Hibernate waits for in-flight saves

- **Decision:** `App.hibernate()` now calls `store.hibernate()` before `backend.hibernate()`. `Store.hibernate()` cancels queued saves and then awaits `save_requests.join()`, so an already-running save finishes while the backend is still alive before the process stops.
- **Rationale:** explicit request to reorder and wait for in-flight saves; `Queue.join()` covers the active request via the drainer's `finally: task_done()` without extra counters or events.
- **Status:** ruff check/format and ty pass; inline check verified queued save release, hibernate waiting for an active save, and DB write completion. Uncommitted.

## 2026-12-26 — Restore proxy hibernate stub

- **Decision:** restored `@abstractmethod Proxy.hibernate()` and `LlamaProxy.hibernate()` as a stub, without yet re-adding the `App.hibernate` call or body behavior.
- **Rationale:** explicit request to bring back the proxy hibernate function for upcoming request/hibernate coordination.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Proxy hibernate runs first in App.hibernate

- **Decision:** `App.hibernate` now calls `proxy.hibernate()` first, then `store.hibernate()`, then `backend.hibernate()`.
- **Rationale:** explicit request so proxy is notified before store flush and backend teardown.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Proxy hibernate parks requests

- **Decision:** `Proxy` has an `awake` event, set initially; `LlamaProxy.hibernate()` clears it, and `handle()` increments in-flight/clears idle then awaits `awake` before calling interceptor/backend. Incoming requests hang while hibernated until the future wake path sets `awake`.
- **Rationale:** explicit request; prevents requests arriving during/after hibernate from touching a stopping or stopped backend, and keeps `idle` false while requests wait so duplicate hibernation is discouraged.
- **Status:** ruff check/format and ty pass; inline check verified `hibernate()` parks a request, clearing idle, and resumes when `awake` is set. Uncommitted.

## 2026-12-26 — App.hibernate waits for proxy idle

- **Decision:** `App.hibernate()` first waits until `proxy.idle` remains set, re-checking after each wakeup, then calls `proxy.hibernate()`, `store.hibernate()`, and `backend.hibernate()`.
- **Rationale:** explicit request to gate hibernation start on zero in-flight proxy requests before closing the `awake` gate for new arrivals.
- **Status:** ruff check/format and ty pass; inline check verified hibernation waits for `proxy.idle` and preserves proxy → store → backend order. Uncommitted.

## 2026-12-26 — App holds hibernate timer

- **Decision:** `App` now holds `timer: asyncio.Task[None] | None` and starts `_hibernate_timer()` in `_run`'s `TaskGroup`; after `HIBERNATE_SECONDS = 60.0` it calls `App.hibernate()`. Timer reset wiring is deferred.
- **Rationale:** explicit request for an app-held one-shot timer invoking hibernate; 60s is a placeholder default pending configuration.
- **Status:** ruff check/format and ty pass; inline check verified timer expiry calls `hibernate()`. Uncommitted.

## 2026-12-26 — Hibernate timer seconds from config

- **Decision:** replaced `App.HIBERNATE_SECONDS` with `Config.hibernate_seconds` (default `60.0`), plumbed through `config.load`, `--hibernate-seconds`, and `App.build`. Added `hibernate_seconds = 60` to `example/config.toml` and replaced the stale `kill_idle_seconds` key in the local test config.
- **Rationale:** explicit request that the timer duration come from config.
- **Status:** ruff check/format and ty pass; inline checks verified config default/override and CLI parsing. Uncommitted.

## 2026-12-26 — App holds config

- **Decision:** `App` now stores `config: Config` directly; removed the duplicated `hibernate_seconds` field and timer reads `self.config.hibernate_seconds`.
- **Rationale:** explicit request to keep the config object itself in App.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Event-based hibernate timer reset

- **Decision:** `App` holds `timer_reset: asyncio.Event`; `reset_timer()` sets it, and `_hibernate_timer()` loops clearing the event then `asyncio.wait_for(timer_reset.wait(), timeout=config.hibernate_seconds)`. Timeout calls `hibernate()` and exits; a reset restarts the full delay without cancelling/recreating the task.
- **Rationale:** one long-lived `TaskGroup` child stays simple to own and reset, avoids storing the group or managing task cancellation/exceptions, and resets coalesce naturally.
- **Status:** ruff check/format and ty pass; inline check verified a reset postpones hibernate by a full delay. Uncommitted.

## 2026-12-26 — Timer extracted into its own class

- **Decision:** moved all timer state and behavior into `src/llama_prefix_cache/timer.py` as `Timer` (`seconds`, `on_expire`, `reset_event`, `task`, `reset()`, `run()`). `App` now owns `timer: Timer` and schedules `timer.run()` in the `TaskGroup`; `App.reset_timer()` and `_hibernate_timer()` were removed.
- **Rationale:** explicit request to move all timer-related logic into a new struct/class.
- **Status:** ruff check/format and ty pass; inline check verified `Timer.reset()` restarts the full delay before calling `on_expire`. Uncommitted.

## 2026-12-26 — Timer uses asyncio.Timeout.reschedule

- **Decision:** supersedes the custom reset-event loop. `Timer` now enters `asyncio.timeout(self.seconds)` and waits on a never-set `asyncio.Event`; `reset()` calls `timeout.reschedule(loop.time() + self.seconds)`.
- **Rationale:** stdlib `asyncio.Timeout` already owns the resettable deadline and timeout callback; avoids a hand-rolled event/wait loop.
- **Status:** ruff check/format and ty pass; inline check verified `reschedule` restarts the full delay. Uncommitted.

## 2026-12-26 — Timer clears expired timeout before callback

- **Decision:** `Timer.run()` clears `self.timeout` before awaiting `on_expire()`, so a reset during hibernation is a safe no-op rather than rescheduling an expired `asyncio.Timeout`.
- **Rationale:** calling `reschedule()` on an expired timeout raises `RuntimeError`.
- **Status:** ruff check/format and ty pass; inline check verified expiry, reschedule, and reset during `on_expire` are safe. Uncommitted.

## 2026-12-26 — Rename App timer field

- **Decision:** renamed `App.timer` to `App.hibernate_timer`.
- **Rationale:** explicit request to name the field something else; `hibernate_timer` states what the timer triggers.
- **Status:** ruff check/format and ty pass; uncommitted.

## 2026-12-26 — Longer hibernate default

- **Decision:** changed the `hibernate_seconds` default from `60.0` to `3600.0` (one hour) and updated `example/config.toml` to match.
- **Rationale:** explicit request for a much longer default; 60 seconds was only a test/placeholder value.
- **Status:** ruff check/format and ty pass; inline check confirmed the loaded default is `3600.0`. Uncommitted.

## 2026-12-26 — Hibernate duration configured in minutes

- **Decision:** renamed `Config.hibernate_seconds` and `--hibernate-seconds` to `hibernate_minutes` and `--hibernate-minutes`, with default `60.0` minutes; `App` converts to seconds when constructing `Timer`. Updated `example/config.toml` to `hibernate_minutes = 60` and the local test config to `hibernate_minutes = 1` to preserve its 60-second test delay.
- **Rationale:** explicit request that minutes are a better unit for the hibernate duration.
- **Status:** ruff check/format and ty pass; inline check verified config default, override, and CLI parsing. Uncommitted.

## 2026-12-26 — Idle-state timer replaces resettable timer

- **Decision:** supersedes the resettable timer design. `Proxy` now has complementary `idle` and `busy` events; `LlamaProxy.handle()` clears `idle`/sets `busy` on entry and clears `busy`/sets `idle` when in-flight requests reach zero. `Timer` takes `seconds`, `on_expire`, `idle`, and `busy`; `run()` waits for `idle`, races `busy.wait()` against `asyncio.timeout(seconds)`, and on timeout calls `on_expire()` and returns. Removed `Timer.reset()`, `Timer.timeout`, and `Timer.task`. `App.hibernate()` no longer waits on `proxy.idle`. `App._run()` schedules `hibernate_timer.run()` without storing the task.
- **Rationale:** explicit request to count only continuous inactivity: start the countdown when the proxy is idle and cancel it when a request arrives, so a long generation is never torn down or hibernated immediately after it finishes.
- **Status:** ruff check/format and ty pass; inline check verified busy cancels the countdown and idleness after completion starts a fresh full delay. Uncommitted.

## 2026-12-26 — Start/cancel TimerHandle replaces idle-state timer task

- **Decision:** supersedes the idle/busy event Timer. Removed `Proxy.idle`, `Proxy.busy`, `Timer.run()`, and the long-lived timer task. `Timer` is synchronous around `loop.call_later()` / `asyncio.TimerHandle`: `start()` schedules a full delay after cancelling any prior handle, and `cancel()` cancels the handle. `LlamaProxy` receives the timer, calls `cancel()` on request entry, and calls `start()` when in-flight requests reach zero. `Proxy.hibernate()` became synchronous (`awake.clear()`). `App._run()` stores its active `TaskGroup`, starts the timer once after `backend.start()`, and cancels it in `finally`. `App._on_hibernate_timer()` closes the proxy gate synchronously and creates the async `App.hibernate()` task in that group.
- **Rationale:** explicit request to rethink from scratch with a simpler start/cancel timer; removes separate idle/busy events and timer task state while keeping gate closure atomic on expiry and TaskGroup error supervision.
- **Status:** ruff check/format and ty pass; inline checks verified start/cancel/restart, proxy cancellation/start transitions, and TaskGroup callback scheduling. Uncommitted.

## 2026-12-26 — Remove App task_group reference

- **Decision:** supersedes scheduling hibernate from the timer callback via a stored `App.task_group`. `Timer` now owns an `expired: asyncio.Event`; on expiry it invokes the sync `on_expire` callback (which closes the proxy gate) and then sets `expired`. `App._run()` schedules a supervised `_hibernate_when_expired()` task in the `TaskGroup` that awaits `hibernate_timer.expired` and runs `App.hibernate()`. Removed `App.task_group`.
- **Rationale:** explicit dislike of storing the `TaskGroup` on `App`; the expiry event keeps hibernate task supervision ordinary while the callback still closes the gate synchronously before any request can proceed.
- **Status:** ruff check/format and ty pass; inline check verified expiry closes the gate before the watcher wakes, plus cancel and full-delay restart. Uncommitted.

## 2026-12-26 — Add App.wake step

- **Decision:** added `App.wake()` which awaits `backend.start()` and then sets `proxy.awake`.
- **Rationale:** explicit request to start the wake mechanism with an `App` function; backend must be ready before parked requests are released.
- **Status:** ruff check/format and ty pass; not yet wired to parked-request detection, hibernate/wake serialization, or timer re-arming. Uncommitted.

## 2026-12-26 — Pass wake callback into LlamaProxy

- **Decision:** `LlamaProxy` now takes `wake: Callable[[], Awaitable[None]]` and calls `await self.wake()` in `handle()` when `awake` is cleared before awaiting `awake.wait()`. `App.build()` passes `app.wake`.
- **Rationale:** explicit request to start wiring wake triggering by passing a callback to the proxy; keeps the proxy decoupled from `App` while letting parked requests request a backend restart.
- **Status:** ruff check/format and ty pass; inline check verified a request with `awake` cleared triggers wake and restarts the timer on completion. Hibernate/wake serialization and repeated timer watcher cycles remain. Uncommitted.

## 2026-12-27 — Loop the expiry watcher

- **Decision:** `App._hibernate_when_expired()` now loops forever: awaits `hibernate_timer.expired`, clears it, then awaits `App.hibernate()`. It no longer returns after the first hibernation.
- **Rationale:** explicit request to move the expiry wait/hibernate sequence into a loop; ensures later wake and timer cycles can hibernate again without recreating the supervised watcher task.
- **Status:** ruff check/format and ty pass; inline check verified two sequential timer expiries invoke hibernate twice. Uncommitted.

## 2026-12-27 — Serialize wake during hibernate teardown

- **Decision:** `App` now has `wake_lock: asyncio.Lock` and `hibernated: asyncio.Event`. `App.wake()` acquires `wake_lock`, returns if `proxy.awake` is already set, waits for `hibernated`, then starts the backend and sets `proxy.awake`. `_on_hibernate_timer()` clears `hibernated` synchronously before closing the proxy gate; `_hibernate_when_expired()` sets `hibernated` after `App.hibernate()` completes.
- **Rationale:** explicit request to address wake requests arriving during teardown. Waiting on `hibernated` prevents `backend.start()` racing an in-progress `backend.hibernate()`, and `wake_lock` collapses concurrent parked-request wakes into one backend start.
- **Status:** ruff check/format and ty pass; inline check verified wake waits for teardown and two concurrent wake calls start the backend once. Uncommitted.

## 2026-12-27 — Move hibernation lifecycle into Hibernation class

- **Decision:** added `Hibernation` in `src/llama_prefix_cache/hibernation.py`, owning `Proxy`, `Store`, `LlamaBackend`, `Timer`, `wake_lock`, and `hibernation_done`. It handles timer start/cancel (`on_request`, `on_idle` only while `awake`), synchronous expiry gate closure (`_on_expire` clears `hibernation_done` then calls `proxy.hibernate()`), the supervised `run()` hibernate loop, and serialized `wake()` (lock, wait for hibernate completion, restart backend once, open gate, start timer if no requests). `LlamaProxy` now calls `hibernation.on_request()`, `await hibernation.wake()` when `awake` is clear, and `hibernation.on_idle()`. Removed hibernation timer/callback/wake/hibernate methods and fields from `App`; `App._run()` schedules `hibernation.start()`, `hibernation.run()`, and cancels it in `finally`.
- **Rationale:** explicit request to move all hibernation logic into another struct and fix concurrent wake / wake-during-teardown races.
- **Status:** ruff check/format and ty pass; inline checks verified serialized concurrent wakes waiting for teardown, single backend start, gate behavior, on_idle gating, repeated hibernate cycles, and proxy callbacks. Uncommitted.

## 2026-12-27 — Import Hibernation normally in proxy

- **Decision:** `proxy.py` now imports `Hibernation` at runtime instead of under `TYPE_CHECKING`; `hibernation.py` keeps `Proxy` under `TYPE_CHECKING`.
- **Rationale:** explicit request; `proxy -> hibernation` is acyclic at runtime since `hibernation` does not import `proxy` normally.
- **Status:** ruff check/format, ty, and import check pass. Uncommitted.

## 2026-12-27 — Replace hibernation Proxy TYPE_CHECKING import with Protocol

- **Decision:** removed `TYPE_CHECKING` and `.proxy` import from `hibernation.py`; it now defines a structural `HibernatingProxy` Protocol for `awake`, `in_flight_requests`, and `hibernate()`.
- **Rationale:** explicit request to remove the guarded import too; a normal `from .proxy import Proxy` would create a runtime cycle now that `proxy.py` imports `Hibernation` normally.
- **Status:** ruff check/format, ty, and import check pass. Uncommitted.

## 2026-12-26 — Wire hibernate/wake lifecycle

- **Decision:** `App.wake()` now awaits `backend.start()` then calls `proxy.wake()`. `LlamaProxy` takes a `request_wake` callback; a request arriving while `awake` is clear invokes it before parking, and `LlamaProxy.wake()` cancels any timer, sets `awake`, and starts the timer only if no requests are in flight. Request completion starts the timer only while `awake` is set. `App` owns `wake_requested: asyncio.Event`; `_hibernate_loop()` now cycles forever: wait for timer expiry, clear it, skip hibernation if wake was already requested (just reopening the gate), otherwise hibernate, wait for `wake_requested`, clear it, wake, and clear it again after wake to discard requests that arrived during backend startup.
- **Rationale:** explicit request to build the wake mechanism; one supervised lifecycle loop serializes hibernate and wake, ensures requests arriving mid-teardown finish teardown then wake, and re-arms the timer after released requests complete.
- **Status:** ruff check/format and ty pass; inline check with fake backend/store verified hibernate, request during hibernate, wake, request completion, fresh timer, and second hibernate. Uncommitted.

## 2026-12-26 — Simplify hibernate loop

- **Decision:** removed the pre-hibernate `wake_requested` skip branch from `App._hibernate_loop()`; a request arriving after timer expiry now follows the same flow whether teardown has started or hibernation is complete: it parks on `awake` and sets `wake_requested`, hibernate finishes, then the loop wakes.
- **Rationale:** explicit observation that both cases are the same flow.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-26 — App.wake wakes every component

- **Decision:** added `Store.wake()` (no-op for now) and `LlamaBackend.wake()` (delegates to `start()`). `App.wake()` now calls `backend.wake()`, `store.wake()`, then `proxy.wake()`, keeping the request gate closed until backend and store are ready.
- **Rationale:** explicit request that the wake function own waking all components, mirroring `App.hibernate()`.
- **Status:** ruff check/format and ty pass; inline fake-component check verified backend and store wake counts and request release. Uncommitted.

## 2026-12-27 — Serialize hibernate and wake in App

- **Decision:** added `App.lifecycle_lock` and `App.hibernation_done` (initially set). `_on_hibernate_timer()` clears `hibernation_done` synchronously before closing the proxy gate. `App.hibernate()` clears `hibernation_done`, closes the proxy gate, acquires `lifecycle_lock`, runs `store.hibernate()` and `backend.hibernate()`, and sets `hibernation_done` in `finally`. `App.wake()` waits for `hibernation_done`, then under `lifecycle_lock` returns if already awake, starts the backend, sets `proxy.awake`, and starts the idle timer when no requests are in flight. `LlamaProxy.handle()` only re-arms the timer on completion when the proxy is awake. `Timer.start()` clears any stale `expired` event before scheduling.
- **Rationale:** concurrent parked requests collapse into one backend start; a wake arriving during teardown waits for hibernate to finish; a wake whose request is cancelled still arms a full idle window; stale expiry cannot leak across cycles and a cancelled parked request cannot arm a timer while hibernated.
- **Status:** ruff check/format, ty, and inline checks (concurrent wake single start, wake during teardown, timer expiry clearing, and completion gate) pass. Uncommitted.

## 2026-12-27 — Remove duplicate proxy gate close from App.hibernate

- **Decision:** removed `self.proxy.hibernate()` from `App.hibernate()`; the gate is closed only synchronously in `_on_hibernate_timer()`.
- **Rationale:** `App.hibernate()` is only reached via the expiry watcher after the timer callback already closed the gate; the second clear was redundant.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Rename Timer module to hibernation_manager

- **Decision:** renamed `src/llama_prefix_cache/timer.py` to `hibernation_manager.py`, class `Timer` to `HibernationManager`, and `hibernate_timer` fields/parameters to `hibernation_manager`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Keep Timer class name after file rename

- **Decision:** supersedes the class/field rename above. Only `timer.py` was renamed to `hibernation_manager.py`; the class remains `Timer` and fields/parameters remain `hibernate_timer`.
- **Rationale:** explicit correction: only the file rename was requested.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Wrap Timer in HibernationManager

- **Decision:** added `HibernationManager` in `hibernation_manager.py`, holding a `Timer` and forwarding `start()`, `cancel()`, and `expired`; `App` and `LlamaProxy` now hold/type `hibernate_timer` as `HibernationManager`.
- **Rationale:** explicit request to wrap the timer in a hibernation manager type.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Delete _hibernate_when_expired watcher

- **Decision:** removed `App._hibernate_when_expired()` and its `TaskGroup` task in `App._run()`; nothing currently consumes `hibernate_timer.expired` to run `App.hibernate()`.
- **Rationale:** explicit request to delete lines 61-65; also removed the now-dangling task creation.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Rename App hibernate_timer field

- **Decision:** renamed `App.hibernate_timer` to `App.hibernation_manager` and updated its references in `app.py`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Move wake into HibernationManager

- **Decision:** moved `App.wake()` to `HibernationManager.wake()` (needs backend and proxy awake gate); removed the wake callback parameter/field from `LlamaProxy`; `LlamaProxy.handle()` now calls `self.hibernate_timer.wake()`. `App.build()` wires `hibernation_manager.proxy = app.proxy` after constructing the proxy.
- **Rationale:** explicit request that wake live in the hibernation manager and the proxy call it directly.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Move wake callback into HibernationManager

- **Decision:** `HibernationManager` now takes the wake callback and exposes `async wake()`; `LlamaProxy` no longer takes a separate wake callback and calls `hibernate_timer.wake()`.
- **Rationale:** explicit request that the wake callback live in the hibernation manager and the proxy call its wake function.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Rename LlamaProxy hibernate_timer field

- **Decision:** renamed `LlamaProxy` parameter/field `hibernate_timer` to `hibernation_manager` and updated references in `proxy.py`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Rename HibernationManager timer methods

- **Decision:** renamed `HibernationManager.start`/`cancel` to `start_timer`/`cancel_timer` and updated callers in `app.py` and `proxy.py`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Delete App._on_hibernate_timer

- **Decision:** removed `App._on_hibernate_timer`; `HibernationManager` now receives `lambda: app.proxy.hibernate()` as its expire callback.
- **Rationale:** explicit request to delete lines 58-59.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Pass App.hibernate into HibernationManager

- **Decision:** `HibernationManager` now takes `app.hibernate` as its expire callback and schedules it when the timer expires; removed the lambda proxy gate close from `App.build()`.
- **Rationale:** explicit request to pass `App.hibernate` to the hibernation manager and call it on timer expiry.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Add HibernationManager.start task

- **Decision:** added placeholder `async def start()` to `HibernationManager` and scheduled it in `App._run()`'s `TaskGroup`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Move initial start_timer outside TaskGroup

- **Decision:** moved `self.hibernation_manager.start_timer()` before the `async with asyncio.TaskGroup()` block in `App._run()`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Start timer from HibernationManager.start

- **Decision:** moved the initial `start_timer()` call from `App._run()` into `HibernationManager.start()`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Expire sets HibernationManager.expired event

- **Decision:** `HibernationManager` now owns an `expired: asyncio.Event`; `_on_expire()` only sets it, and removed the scheduled hibernate task and `_run_hibernate()`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Watch expired and hibernate in HibernationManager.start

- **Decision:** `HibernationManager.start()` now starts the timer and loops awaiting `expired`, clearing it, and awaiting `hibernate_callback()`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Use Timer.expired directly in HibernationManager

- **Decision:** removed `HibernationManager.expired` and `_on_expire`; `HibernationManager.start()` now awaits `self.timer.expired`, clears it, and calls `hibernate_callback()`. Removed the now-unused `on_expire` callback from `Timer`.
- **Rationale:** explicit request; the timer's own `expired` event is the single expiry signal.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Clear expired event in cancel_timer

- **Decision:** `HibernationManager.cancel_timer()` now clears `self.expired` in addition to cancelling the timer handle.
- **Rationale:** a request cancels the timer on entry; clearing `expired` drops any stale expiry so the manager does not hibernate after a request has arrived.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — HibernationManager owns wake/hibernate via proxy/store/backend

- **Decision:** removed `App.wake` and `App.hibernate`; `HibernationManager` now takes `proxy`, `store`, and `backend` directly and implements `wake()`/`hibernate()` itself. `LlamaProxy` no longer takes `hibernation_manager` in its constructor; `App.build()` assigns it after constructing both.
- **Rationale:** explicit request to drop the callbacks and pass the objects to the manager.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Serialize App.wake and App.hibernate with asyncio.Lock

- **Decision:** added `App.lock: asyncio.Lock` and wrapped `App.wake()` and `App.hibernate()` bodies in `async with self.lock`.
- **Rationale:** explicit request that once hibernate starts, nothing (e.g., a wake) interleaves; `asyncio.Lock` is the async mutual-exclusion primitive.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Add lock after expired wait in HibernationManager

- **Decision:** added `HibernationManager.lock: asyncio.Lock` and wrapped `await self.hibernate_callback()` in `async with self.lock` after `expired` is awaited/cleared.
- **Rationale:** explicit request to add a lock after expired; prepares serialization of hibernate against other lifecycle operations.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Acquire HibernationManager.lock in wake

- **Decision:** `HibernationManager.wake()` now runs `wake_callback()` under `self.lock`, sharing the lock with hibernate.
- **Rationale:** explicit request; a wake during teardown now waits for `hibernate_callback()` to finish instead of running concurrently.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Skip redundant wake when already awake

- **Decision:** `App.wake()` now returns early if `proxy.awake` is already set.
- **Rationale:** explicit request; concurrent wake callers serialize on `HibernationManager.lock`, and queued callers now see `awake` set and skip the redundant `backend.start()`.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Re-check expired under lock before hibernating

- **Decision:** `HibernationManager.start()` now acquires `self.lock` after `expired.wait()`, checks `expired.is_set()` and skips (loops) if a request cleared it, then clears and hibernates.
- **Rationale:** explicit request; a request arriving in the gap between `set()` and the manager resuming clears `expired`, and the manager now honors that instead of hibernating with a request in flight.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Remove unused Timer.expired event

- **Decision:** removed `Timer.expired` field/initialization and the `self.expired.set()` call in `Timer._expire()`; only `HibernationManager.expired` remains.
- **Rationale:** explicit request; the Timer-level event was no longer read anywhere.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Only re-arm timer when proxy is awake

- **Decision:** `LlamaProxy.handle()`'s `finally` now calls `start_timer()` only when `in_flight_requests == 0` and `self.awake.is_set()`.
- **Rationale:** explicit request; a cancelled parked request during hibernation/teardown must not arm the idle timer while the backend is asleep.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-27 — Document no-await invariant before hibernate callback

- **Decision:** added a comment in `HibernationManager.start()` stating there must be no await points between hibernation starting and the proxy being marked not awake, so no request can come in between.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-28 — Rename project to tail-of-llama

- **Decision:** renamed the project, Python package, CLI command, plugin entry-point groups, and docs from `llama-prefix-cache` / `llama_prefix_cache` to `tail-of-llama` / `tail_of_llama`.
- **Rationale:** explicit request.
- **Status:** ruff check/format and ty pass. Uncommitted.

## 2026-12-28 — README rewritten around the current feature set

- **Decision:** `README.md` is replaced with a short description of four things: one working directory holding many `llama.cpp` builds and models with a single `config.toml` selecting one; the persistent prefix cache (`store/` + `cache.db`, longest-prefix restore); idle hibernation; and prompt rewriting marked WIP. It shows the `example/` layout and `config.toml`, the `backend.args` flag rules, precedence, install (`uv sync`), and run (`uv run --project ... serve`, `reset`). The old Why, Design principles, Development, Layout, License, and planned-command sections are dropped.
- **Rationale:** explicit request for a short, information-dense README that reflects what the tool does now rather than its roadmap.
- **Status:** documentation only; no code touched.

## 2026-12-28 — Dummy store plugin moves to core as the default

- **Decision:** `DummyStorePlugin` moves from `built-in-plugins/stores/dummy/` into `src/tail_of_llama/store.py` next to `StorePlugin`, keeping `NAME = "dummy"` and identity `save`/`restore`. The config default `store_plugin = "dummy"` stays unchanged, and `discover()` registers the core dummy after entry-point discovery so `load("dummy")` resolves without the `dummy-store` package. The built-in dummy package, its entry point, and the `dummy-store` dependency/source in `pyproject.toml` are removed; `uv.lock` is regenerated.
- **Rationale:** explicit request: when no store plugin is specified the dummy is the default, so it should be part of core rather than a built-in entry-point package the host might fail to load.
- **Status:** `make check` and ruff format pass. Verified after `uv sync` uninstalled `dummy-store`: no `tail_of_llama.stores` entry points remain, `load("dummy")` is the core class, unspecified config resolves to `dummy`, and `App.build` injects a core `DummyStorePlugin` at `path`. Uncommitted. Superseded by the rename below.

## 2026-12-28 — Default store plugin is called default, not dummy

- **Decision:** the core store plugin is renamed from `DummyStorePlugin` to `DefaultStorePlugin`: `NAME = "default"`, the config default `store_plugin` is `"default"`, and `README.md`/`example/config.toml` use `"default"`. Discovery registers the core default under that name; `"dummy"` no longer resolves. Identity `save`/`restore` behavior is unchanged.
- **Rationale:** explicit request.
- **Status:** `make check` and ruff format pass. Verified: `load("default")` is the core class, unspecified config resolves to `default`, `App.build` injects a `DefaultStorePlugin`, and `load("dummy")` raises `LookupError`. Uncommitted. The discovery registration is superseded below.

## 2026-12-28 — Default store plugin is not discovered

- **Decision:** `discover()` registers only entry-point plugins again; the core `DefaultStorePlugin` is not seeded into it, so `load("default")` raises `LookupError`. `Config.store_plugin` is now `str | None` with `None` as the unspecified default, and `App.build` instantiates `DefaultStorePlugin` directly when the config value is `None` or `"default"`, otherwise loading the named entry-point plugin. `NAME`, identity `save`/`restore`, and the core location are unchanged.
- **Rationale:** explicit request: the default store plugin is part of the code, so it needs no discovery.
- **Status:** `make check` and ruff format pass. Verified: `"default"` is absent from `discover()` (open-code still found), unspecified config builds with a directly instantiated `DefaultStorePlugin`, explicit `"default"` does too, and an unknown name still raises `LookupError`. Uncommitted.

## 2026-12-28 — Plugins can live in the working directory

- **Decision:** in addition to installed entry-point plugins, `discover()` scans package folders under `<cwd>/plugins/` (folder name is the plugin `NAME` with `-` replaced by `_`, exactly one `Plugin` subclass exposed from the package `__init__.py`). The plugins directory is inserted at the front of `sys.path` only for the scan; folders shadowing standard library modules, duplicates, non-plugins, and broken packages are warn-skipped. Local plugins register after entry-point plugins and override them by `NAME`; selection is unchanged via `store_plugin`/`client_plugins`, and the core default store plugin remains directly instantiated by `App.build`.
- **Rationale:** explicit request for a plugin folder inside the working directory, with package folders agreed as the layout.
- **Status:** `make check` and ruff format pass. Verified manually in a temporary working directory: a local client (`foo-bar`) and store (`baz-store`, class in a submodule re-exported from `__init__.py`) build through `App.build`; broken, non-plugin, stdlib-shadow (`json`), and installed-shadow (`open_code`) folders are warn-skipped with stdlib `json` intact and `sys.path` restored. Uncommitted.

## 2026-12-29 — Rename project to tail-of-the-llama

- **Decision:** renamed the project, Python package, CLI command, plugin entry-point groups, and docs from `tail-of-llama` / `tail_of_llama` to `tail-of-the-llama` / `tail_of_the_llama`. Supersedes the 2026-12-28 rename to `tail-of-llama`.
- **Rationale:** explicit request.
- **Status:** `make check` and ruff format pass. Verified after `uv sync`: `tail-of-the-llama --version`/`--help` work, `discover()` still finds `open-code` under `tail_of_the_llama.clients`, and the old `tail_of_llama` module no longer imports. `uv.lock` regenerated. Uncommitted.

## 2026-12-29 — Rename checkout folder and GitHub repository to tail-of-the-llama

- **Decision:** the local checkout moves from `tail-of-llama/` to `tail-of-the-llama/`, and the GitHub repository `matrixhead/tail-of-llama` is renamed to `matrixhead/tail-of-the-llama` via `gh repo rename`; the `origin` remote URL is updated to match. Extends the `tail-of-the-llama` rename above to the folder and remote.
- **Rationale:** explicit request.
- **Status:** `.venv` and caches rebuilt in the new location (`uv sync`); `make check` and `tail-of-the-llama --version` pass, and `git ls-remote origin` resolves at the new URL. Code changes remain uncommitted/unpushed.

## 2026-12-29 — CLI command switches to totl

- **Decision:** `totl` becomes the primary CLI command (`[project.scripts]`), with `tail-of-the-llama` kept as an alias to the same `main`. The argparse `prog` is derived from the invoked name (`totl` when run as `python -m tail_of_the_llama`), so help/version follow the command used. `README.md` and `AGENTS.md` use `totl`. The project, distribution, Python package, and plugin entry-point groups stay `tail-of-the-llama` / `tail_of_the_llama`.
- **Rationale:** explicit request for the short abbreviation as the CLI name; no common CLI tool named `totl` was found.
- **Status:** `make check` passes. Verified after `uv sync`: `totl --version`/`--help` show `totl`, `tail-of-the-llama --version` still works as the alias, and `python -m tail_of_the_llama --version` reports `totl`. Uncommitted.

## 2026-12-29 — Default port is 7071

- **Decision:** the proxy listen port default changes from `8080` (code) / `18080` (example and README) to `7071` — leetspeak for TOTL (7=T, 0=O, 7=T, 1=L) — in `config.py` `DEFAULTS`, the `cli.py` `--port` help text, `example/config.toml`, and `README.md`. The backend fallback port (`8081`) is unchanged. The local test folder's `config.toml` still uses `8082` (matched to pi's `qwen-local` provider) and is untouched.
- **Rationale:** explicit request; 7071 is the name-derived port despite also being the Azure Functions Core Tools local default and the Zimbra admin port, neither of which collides on a `127.0.0.1`-only listener unless co-hosted.
- **Status:** `make check` passes; `totl serve --help` shows `(default: 7071)` and `load()` with no port resolves to `7071`. No `8080`/`18080` remain in tracked code/docs outside historical `log.md` entries. Uncommitted.

## 2026-12-29 — Store.run owns store background tasks

- **Decision:** `App._run` now starts `Store.run()` instead of `Store.drain_save_requests()`. `Store.run()` opens an internal `asyncio.TaskGroup` and creates `drain_save_requests()` inside it, giving the store a single lifecycle entry point whose internal task composition (e.g. adding pruning later) is the store's concern.
- **Rationale:** explicit request; App should only launch the store's lifecycle, while Store juggles draining and future pruning internally under the outer TaskGroup's cancellation/error propagation.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Stub Store.prune task

- **Decision:** `Store.run()`'s internal TaskGroup now also creates `Store.prune()`, added as a no-op `...` stub. Races with saves/restores are explicitly deferred for now.
- **Rationale:** explicit request to reserve the pruning task slot in the store's internal group without implementing pruning yet.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Store imports LlamaBackend normally

- **Decision:** removed the `TYPE_CHECKING` guard around `LlamaBackend` in `store.py` and imported it at top level.
- **Rationale:** the earlier circular-import reason no longer applies; `store.py` → `backend.llama` has no runtime cycle back to `store`.
- **Status:** `make check` passes and importing `store`/`app` succeeds. Uncommitted.

## 2026-12-29 — Store.prune runs on a five-minute interval

- **Decision:** `Store.prune()` now loops forever, awaiting `asyncio.sleep(PRUNE_INTERVAL_SECONDS)` (300 seconds) before each pass; the pass itself remains a `...` stub.
- **Rationale:** explicit request; pruning does not need to run continuously, so it sleeps between attempts until the real pruning logic is added.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Store.prune waits for save queue to drain

- **Decision:** before each pruning pass, `Store.prune()` now awaits `self.save_requests.join()`, so it waits until no save request is queued or in flight.
- **Rationale:** explicit request; avoid pruning while saves are pending until race handling is designed.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Rename Store.prune to Store.prune_lru

- **Decision:** renamed `Store.prune()` to `Store.prune_lru()` and updated the task created in `Store.run()`.
- **Rationale:** explicit request; makes the intended LRU eviction policy explicit in the name.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Add last_used column to prefixes

- **Decision:** `prefixes` gains `last_used INTEGER NOT NULL` storing `time.time_ns()`. `Db.put` writes the current time on insert/upsert, and `Db.find` bumps `last_used` on the matched prefix row. No migration is provided; the existing test `cache.db` and all slot files under the test `store/` were deleted (`.gitkeep` kept).
- **Rationale:** explicit request; recency tracking is the basis for LRU pruning, and old data was accepted as disposable rather than migrated.
- **Status:** `make check` passes; smoke-checked put/find/miss on a temp db. Uncommitted.

## 2026-12-29 — Add MAX_STORE_SIZE_GB constant

- **Decision:** added `MAX_STORE_SIZE_GB = 50.0` in `store.py` next to `PRUNE_INTERVAL_SECONDS`, not yet used by `prune_lru`.
- **Rationale:** explicit request for a maximum store size in GB as a constant; 50 GB chosen as a placeholder.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Set MAX_STORE_SIZE_GB to 7

- **Decision:** `MAX_STORE_SIZE_GB` changed from `50.0` to `7.0`.
- **Rationale:** explicit request.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Store plugins report effective size in its own column

- **Decision:** `StorePlugin.save` now returns `(id, effective_size)` (bytes), so every store plugin reports the effective stored size. `DefaultStorePlugin` (and the example dummy plugin) report the saved file's `st_size`; `RungStorePlugin` keeps raising `NotImplementedError`. The size is stored in a new `prefixes.effective_size INTEGER NOT NULL CHECK (effective_size >= 0)` column, not in `SlotMeta` JSON, and `Db.put` takes it as an argument. No migration; existing data is disposable.
- **Rationale:** explicit request; all plugins report effective size, but it is store bookkeeping rather than plugin metadata, so it belongs in its own column.
- **Status:** `make check` passes; smoke-checked plugin size report, `Db.put`/`find`, and column storage on a temp db. Uncommitted.

## 2026-12-29 — Effective size lives in SlotMeta JSON

- **Decision:** supersedes the `effective_size` column from the previous entry. `SlotMeta` gains `effective_size: int` validated as a non-negative non-bool integer, stored in the `meta` JSON; the `prefixes` table returns to `prefix`/`id`/`meta`/`last_used`, and `Db.put(tokens, id, meta)` no longer takes a size argument. All store plugins still report effective size via `save() -> (id, effective_size)`.
- **Rationale:** explicit request; effective size belongs in `meta`, not its own column.
- **Status:** `make check` passes; smoke-checked meta JSON round-trip and column set on a temp db. Uncommitted.

## 2026-12-29 — SaveResult dataclass for StorePlugin.save

- **Decision:** `StorePlugin.save` now returns a frozen `SaveResult(id: str, effective_size: int)` dataclass instead of a `(id, effective_size)` tuple; `DefaultStorePlugin`, `RungStorePlugin`, the example dummy plugin, and `Store.drain_save_requests` use it.
- **Rationale:** explicit request for a struct instead of a tuple.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Remove unused RungStorePlugin

- **Decision:** removed `RungStorePlugin` from `store.py`; it was only a `NotImplementedError` stub with no references in the codebase or plugins.
- **Rationale:** explicit request to remove the unused class.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Add StorePlugin.delete returning deleted size

- **Decision:** `StorePlugin` gains abstract `delete(self, id: str) -> int`, returning the number of bytes freed. `DefaultStorePlugin` and the example dummy plugin unlink `path / id`, return the file's `st_size` before unlinking, and return `0` when the file is missing.
- **Rationale:** explicit request; store plugins report the effective deleted size for pruning/size accounting.
- **Status:** `make check` passes; smoke-checked delete size and missing-file `0`. Uncommitted.

## 2026-12-29 — Implement prune_lru eviction loop

- **Decision:** `Store.prune_lru()` now measures the store folder's file sizes (`plugin.path.rglob("*")`), compares against `MAX_STORE_SIZE_GB * 1024**3`, and while over the limit deletes the oldest DB row one by one: `plugin.delete(id)` reports bytes freed, `Db.delete(tokens)` removes the row, and the freed bytes are subtracted from the measured size until it reaches the limit (or the DB is empty). Added `Db.oldest()` returning `(tokens, id)` ordered by `last_used ASC` (with `_unpack_tokens`).
- **Rationale:** explicit request; LRU eviction loop to keep store under the configured size.
- **Status:** `make check` passes; smoke-checked eviction order and stop threshold on a temp store/db. Uncommitted.

## 2026-12-29 — Delete LRU rows by packed prefix

- **Decision:** removed `_unpack_tokens`; `Db.oldest()` returns the stored `prefix` BLOB and `id`, and `Db.delete_prefix(prefix: bytes)` deletes directly by primary key. `Store.prune_lru()` passes the BLOB through without token round-tripping. `Db.delete(tokens)` is replaced by `delete_prefix`.
- **Rationale:** explicit request; LRU selection already yields the packed prefix key, so unpacking tokens back and repacking them to delete was unnecessary.
- **Status:** `make check` passes. Uncommitted.

## 2026-12-29 — Delete saved slots engulfed by a new save

- **Decision:** after a save is stored, `Store.drain_save_requests()` queries `Db.prefixes_of(tokens)` (all stored prefixes of the new token sequence, including an exact match) and deletes each old row with `plugin.delete(old_id)` (skipped when `old_id == saved.id`) plus `Db.delete_prefix(prefix)` before inserting the new row. Added `Db.prefixes_of(tokens) -> list[tuple[bytes, str]]`.
- **Rationale:** explicit request; a newly saved longer prefix makes any previously saved shorter prefix of the same sequence redundant, so its slot file and DB row are removed immediately instead of waiting for LRU pruning.
- **Status:** `make check` passes; smoke-checked with a temp store/db that saving `[1,2,3]` deletes `[1,2]`, saving `[1,2,3,4]` deletes `[1,2,3]`, and non-prefix `[4]` survives. Uncommitted.

## 2026-12-30 — Skip queued saves engulfed by newer requests

- **Decision:** `Store` uses `SaveRequestQueue(asyncio.Queue[SaveRequest])` with `is_engulfed(request)` checking whether any request still waiting in the queue has `request.tokens` as a token prefix. `Store.drain_save_requests()` skips a picked request when `is_engulfed()` is true, releasing its slot and marking the queue item done via the existing `finally`.
- **Rationale:** explicit request; if a newer queued save already extends the picked request's prefix, saving the shorter one only to delete it when the newer save completes is wasted work.
- **Status:** `make check` passes; smoke-checked with a temp store/db that queued `[1,2]` followed by `[1,2,3]` and `[4,5]` saves only slots 1 and 2, releases all slots, and leaves only the longer/newer rows. Uncommitted.

## 2026-12-30 — Move prune interval and max store size into config

- **Decision:** removed `PRUNE_INTERVAL_SECONDS` and `MAX_STORE_SIZE_GB` constants from `store.py`. Added config keys `prune_interval_seconds` (default `300.0`) and `max_store_size_gb` (default `7.0`) to `Config`, `DEFAULTS`, `config.load()`, and `totl serve` flags `--prune-interval-seconds` / `--max-store-size-gb`; `App.build()` passes them to `Store`, whose `prune_lru()` uses its instance fields. Updated `example/config.toml` and the README config example.
- **Rationale:** explicit request; prune scheduling and size limit are deployment settings rather than hard-coded constants.
- **Status:** `make check` passes; verified default and overridden config values load correctly. Uncommitted.

## 2026-12-30 — Skip saves for non-2xx chat completions

- **Decision:** `LlamaInterceptor.handle_chat_completions_response()` now treats any response with status outside `200 <= status < 300` like the exception path: clear the slot's tracked tokens (`slots.update(slot, [])`), release the slot immediately, and do not enqueue a save. Upstream status/body are still forwarded unchanged.
- **Rationale:** `llama-server` errors such as context-overflow 400s never evaluated the request, so saving the slot and mapping it to the requested tokens would store a bogus cache entry and risk the drainer failing (or running with a slot that never processed the request).
- **Status:** `make check` and `ruff format --check` pass. Uncommitted.

## 2026-12-30 — Error boundary for save drainer and LRU pruner

- **Decision:** converted the store/pruner seams to `Result`: `LlamaApi.save`/`LlamaBackend.save` return `Result[str, BackendError]` (`Unreachable | Rejected`), `Db.put`/`oldest`/`prefixes_of`/`delete_prefix` return `Result[..., DbError]` (`Sqlite`), and plugin `save`/`delete` exceptions are wrapped by `Store` into `Err(PluginFailed(name, exc))`. `Store.drain_save_requests()` and `Store.prune_lru()` match `Err`, clear slot tokens on a failed save or break the current prune pass on a failed step, and continue; logger deliberately omitted with `# TODO: log ...` comments at each failure branch.
- **Rationale:** a failed background save or prune (backend error, plugin OSError, sqlite error) previously escaped `Store.run()`'s `TaskGroup` and killed the whole proxy even though the user request had succeeded.
- **Status:** `make check`, `ruff format --check`, and a fake-backend/plugin smoke check confirm the drainer survives backend/plugin failures, clears slot tokens, releases slots, and keeps draining. Uncommitted.

## 2026-12-30 — Store exceptions in error variants instead of parsed fields

- **Decision:** supersedes the field shapes in the previous entry. `Rejected(exc: aiohttp.ClientResponseError)`, `Unreachable(exc: aiohttp.ClientError)`, and `Sqlite(exc: sqlite3.Error)` hold the original exception rather than extracted `status`/`message`/`str(exc)` strings.
- **Rationale:** explicit request; wrapping the exception preserves its type, fields, and traceback for the edge/logging while the variant class still classifies the failure.
- **Status:** `make check` and `ruff format --check` pass. Uncommitted.

## 2026-12-30 — Rename Store._persist to _handle_save_request

- **Decision:** renamed `Store._persist` to `Store._handle_save_request` (and its call in `drain_save_requests`).
- **Rationale:** explicit request; the old name did not say what the method handles.
- **Status:** `make check` and `ruff format --check` pass. Uncommitted.

## 2026-12-30 — Convert restore seams to Result

- **Decision:** `LlamaApi.restore`/`LlamaBackend.restore` return `Result[None, BackendError]` (`Unreachable | Rejected`) like `save`. `Store.restore` returns `Result[bool, StoreError]` with plugin `restore` exceptions wrapped into `PluginFailed`. `LlamaInterceptor.handle_chat_completions` matches the result and continues on `Err` as a cache miss, with a `# TODO: log restore failure` comment.
- **Rationale:** explicit request; restore can fail on an unreachable backend or a rejected slot restore and previously raised into the chat request path as a 500 instead of degrading to a cold request.
- **Status:** `make check` and `ruff format --check` pass. Uncommitted.

## 2026-12-30 — Raise example context size to 32768

- **Decision:** `example/config.toml` and the README config example set `"-c" = 32768` instead of `4096`, matching the local test config.
- **Rationale:** 4096 was a leftover from the 2026-12-21 smoke test; real agent requests (~6.8k prompt tokens) were rejected with 400 out of the box.
- **Status:** config-only change. Uncommitted.
