# qwen4-store

A byte-exact, content-addressed store for Qwen4 (v4) slot files. Nodes
deduplicate against each other, every node is independently restorable, and
every rebuild is verified against the SHA-256 recorded from the original file.

Measured on the 39 nodes currently in `qwen4-35b-a3b/cache/prefixes`:

| | logical | stored |
|---|---:|---:|
| dense recurrent states | 8.336 GB | 3.193 GB (57 unique of 126) |
| attention + indexer KV | 1.284 GB | 0.346 GB (73,020 chunks) |
| manifests | — | 13.5 MB |
| **total** | **9.620 GB** | **3.552 GB** |

**6.07 GB saved (63.1%). 39/39 files rebuilt byte-identically.**

Cost: ~0.35 s to ingest a node, ~0.3 s to restore one, 42 s to index the whole
store, 29 s to rebuild and verify all 39.

## Usage

```sh
# index the slot files (default: ../qwen4-35b-a3b/cache/prefixes)
./store.py ingest

# rebuild every node in memory and compare its hash with the original
./store.py verify

# rebuild one node to a file (hash is checked before it is reported as done)
./store.py restore prefix-3cad1c5a95d1f614-q4_0_q4_0-IQ2_XXS.bin /tmp/node.bin

./store.py list     # nodes with token counts and sizes
./store.py stats    # store size and dedup summary
```

The store defaults to `~/.cache/q4store` and never writes inside the
repository. `chunker.c` is compiled there on first use.

## How a file is stored

```
[ preamble + attention KV ]  -> CDC chunks, content-addressed
[ recurrent state 66 MB ]    -> SHA-256 keyed, 4-plane shuffle + zstd -1
[ indexer KV ]               -> CDC chunks, content-addressed
[ SCKP appendix ]            -> headers as chunks, each checkpoint payload
                                as another SHA-256 keyed state
```

A manifest records the segment list plus the SHA-256 of the original file.
Restoring concatenates segments; that is the whole algorithm. No parent chain,
no delta, no replay.

Chunking is content-defined: 1 KiB minimum, 4 KiB average, 16 KiB maximum,
gear rolling hash. Fixed-size blocks do not work here — a different token count
shifts every tensor offset, so fixed 4 KiB blocks recover only 4.9% while CDC
recovers 73% of the attention bytes.

## Why it is exact

- All transforms are byte-reversible. Nothing is quantized, rounded or
  low-ranked.
- The hash is taken from the file on disk at ingest, never from a reassembled
  copy.
- Two identity levels: node identity for matching, full-file SHA-256 for
  integrity. A shared token prefix is *not* enough to share bytes — the same
  tokens computed on a different batch schedule produce different state.
- Layout is keyed on a parsed fingerprint, never on the file-name tag.

## Where the savings come from

On this store, 4.57 GB of the win is exact duplicate elimination: 87 checkpoint
payloads contain only 57 distinct states, because rollback boundaries are
captured at the same depths down a shared history. A further 0.94 GB is
duplicate attention KV. Only 0.60 GB comes from the byte-plane codec.

The codec is applied only to states that survive the hash check, and it is the
reason a state costs 56.2 MB instead of 66.2 MB. zstd level 1 is used
deliberately: level 19 costs 22 s per state to save another 0.15 MB.

## Limits

- **Qwen4 v4 slot files only.** The parser is `parse_v4.py`, which walks every
  file to exact EOF and rejects anything it cannot fully account for.
- **No eviction yet.** Chunks and states have no refcounts, so deleting a node
  would not free anything. Adding refcounts is the next step.
- **Not wired into `tools/kv-cache.py`.** Saves and restores still go through
  the flat per-slot files; this is the storage layer only.
- **Live restore tested, not automated.** An assembled node was restored into
  the running server: `n_restored` and `n_read` matched the original file
  exactly. A stripped copy (appendix removed) was also accepted and restored
  the same 1824 tokens while reading 198 MB less.

## Files

- `store.py` — the store: ingest, verify, restore, list, stats
- `parse_v4.py` — v4 slot-file parser (validates every file to exact EOF)
- `chunker.c` — content-defined chunker, compiled on demand
