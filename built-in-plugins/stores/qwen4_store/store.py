#!/usr/bin/env python3
"""Byte-exact content-addressed store for Qwen4 (v4) slot files.

A slot file is split into four kinds of region:

  [ preamble + attention KV ]   -> CDC chunks, content-addressed
  [ recurrent state, 66 MB ]    -> SHA-256 keyed, 4-plane shuffle + zstd
  [ indexer KV ]                -> CDC chunks, content-addressed
  [ SCKP appendix ]             -> headers as chunks, every checkpoint payload
                                   as another SHA-256 keyed state

Every node manifest records the SHA-256 of the file that was on disk at ingest
time. Rebuilding a node concatenates its segments and is verified against that
hash, so a node is restored exactly or not at all.

The only model-specific knowledge is the parser (parse_v4.py), which validates
each file to exact EOF before it is accepted.

Usage:
    store.py ingest  [--files DIR] [--store DIR] [--only SUBSTR]
    store.py verify  [--store DIR] [--only SUBSTR]
    store.py restore NAME OUT [--store DIR]
    store.py list    [--store DIR]
    store.py stats   [--store DIR]

Nothing is written inside the repository: the store defaults to
~/.cache/q4store.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
import time

import parse_v4 as P
import zstandard as zstd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FILES = os.path.join(HERE, os.pardir, "qwen4-35b-a3b", "cache", "prefixes")
DEFAULT_STORE = os.path.expanduser("~/.cache/q4store")

# content-defined chunking: 1 KiB minimum, 4 KiB average, 16 KiB maximum
CDC_MIN, CDC_AVG_LOG2, CDC_MAX = 1024, 12, 16384


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def ensure_chunker(store_dir: str) -> str:
    """Build chunker.c next to the store on first use."""
    exe = os.path.join(store_dir, "chunker")
    src = os.path.join(HERE, "chunker.c")
    if os.path.exists(exe):
        if os.path.getmtime(exe) >= os.path.getmtime(src):
            return exe
    os.makedirs(store_dir, exist_ok=True)
    cc = os.environ.get("CC", "cc")
    subprocess.run([cc, "-O2", "-o", exe + ".tmp", src], check=True)
    os.replace(exe + ".tmp", exe)
    os.chmod(exe, 0o755)
    return exe


class SlotStore:
    def __init__(self, path: str, create: bool = False):
        self.path = os.path.abspath(path)
        self.chunk_pack = os.path.join(self.path, "chunks.pack")
        self.state_pack = os.path.join(self.path, "states.pack")
        self.manifest_dir = os.path.join(self.path, "manifests")
        self.index_path = os.path.join(self.path, "index.json")
        self.chunks: dict[str, list[int]] = {}
        self.states: dict[str, list] = {}
        self.logical_chunk = 0
        self.logical_state = 0
        self.stored_chunk = 0
        self.stored_state = 0
        self._cf = None
        self._sf = None
        if create:
            os.makedirs(self.manifest_dir, exist_ok=True)
            self._cf = open(self.chunk_pack, "r+b" if os.path.exists(self.chunk_pack) else "wb")
            self._sf = open(self.state_pack, "r+b" if os.path.exists(self.state_pack) else "wb")
            self._cf.seek(0, os.SEEK_END)
            self._sf.seek(0, os.SEEK_END)
            self.coff = self._cf.tell()
            self.soff = self._sf.tell()

    # -- persistence -------------------------------------------------------
    def load(self):
        if not os.path.exists(self.index_path):
            raise SystemExit(f"no store index at {self.index_path}")
        idx = json.load(open(self.index_path))
        self.chunks = idx["chunks"]
        self.states = idx["states"]
        self.logical_chunk = idx.get("logical_chunk", 0)
        self.logical_state = idx.get("logical_state", 0)
        self.stored_chunk = idx.get("stored_chunk", 0)
        self.stored_state = idx.get("stored_state", 0)
        return self

    def save_index(self):
        tmp = self.index_path + ".tmp"
        json.dump(
            {
                "chunks": self.chunks,
                "states": self.states,
                "logical_chunk": self.logical_chunk,
                "logical_state": self.logical_state,
                "stored_chunk": self.stored_chunk,
                "stored_state": self.stored_state,
                "cdc": [CDC_MIN, CDC_AVG_LOG2, CDC_MAX],
            },
            open(tmp, "w"),
        )
        os.replace(tmp, self.index_path)

    def close(self):
        for f in (self._cf, self._sf):
            if f:
                f.close()
        self._cf = self._sf = None

    # -- ingest ------------------------------------------------------------
    def put_chunk(self, b: bytes) -> str:
        cid = hashlib.blake2b(b, digest_size=16).hexdigest()
        self.logical_chunk += len(b)
        if cid not in self.chunks:
            self.chunks[cid] = [self.coff, len(b)]
            self._cf.write(b)
            self.coff += len(b)
            self.stored_chunk += len(b)
        return cid

    def put_state(self, b: bytes) -> str:
        h = sha256_bytes(b)
        self.logical_state += len(b)
        if h not in self.states:
            n = len(b)
            if n % 4:
                raise ValueError(f"state length {n} is not 4-byte aligned")
            planes = [b[i::4] for i in range(4)]
            base, lens = self.soff, []
            for p in planes:
                c = zstd.ZstdCompressor(level=1).compress(bytes(p))
                self._sf.write(c)
                self.soff += len(c)
                self.stored_state += len(c)
                lens.append(len(c))
            self.states[h] = [base, lens, n]
        return h

    def chunked(self, path: str, start: int, length: int, tag: str) -> list[int]:
        exe = ensure_chunker(self.path)
        out = os.path.join(self.path, "len.tmp")
        subprocess.run(
            [
                exe,
                "cdc",
                path,
                str(start),
                str(length),
                str(CDC_MIN),
                str(CDC_AVG_LOG2),
                str(CDC_MAX),
                out,
            ],
            check=True,
        )
        raw = open(out, "rb").read()
        os.unlink(out)
        lengths = list(struct.unpack(f"<{len(raw) // 4}I", raw))
        if sum(lengths) != length:
            raise ValueError(f"chunker mismatch for {path}: {sum(lengths)} != {length}")
        return lengths

    def ingest(self, path: str, name: str) -> dict:
        info = P.parse_file(path, do_sha=False)
        if not info["exact_eof"]:
            raise ValueError(f"{name}: parser did not reach exact EOF")
        size = info["size"]
        secs = {s["label"]: (s["offset"], s["bytes"]) for s in info["sections"]}
        rec_off, rec_len = secs["recurrent"]
        ck = info.get("checkpoints")
        ck_off = ck["offset"] if ck else size
        idx_off, idx_len = rec_off + rec_len, ck_off - (rec_off + rec_len)

        with open(path, "rb") as f:
            blob = f.read()
        if len(blob) != size:
            raise ValueError(f"{name}: short read")
        original = sha256_bytes(blob)

        segs: list[list] = []

        def add_range(start: int, length: int, label: str):
            if length <= 0:
                return
            lengths = self.chunked(path, start, length, f"{name}.{label}")
            pos = start
            for n in lengths:
                segs.append(["c", self.put_chunk(blob[pos : pos + n]), n])
                pos += n

        add_range(0, rec_off, "kv")
        segs.append(["s", self.put_state(blob[rec_off : rec_off + rec_len]), rec_len])
        add_range(idx_off, idx_len, "idx")

        if ck:
            p = ck_off
            segs.append(["c", self.put_chunk(blob[p : p + 12]), 12])
            p += 12
            for _ in range(ck["count"]):
                segs.append(["c", self.put_chunk(blob[p : p + 16]), 16])
                p += 16
                for _b in ("tgt", "dft", "spec"):
                    n = struct.unpack("<Q", blob[p : p + 8])[0]
                    segs.append(["c", self.put_chunk(blob[p : p + 8]), 8])
                    p += 8
                    if n:
                        segs.append(["c", self.put_chunk(blob[p : p + 8]), 8])
                        p += 8
                        segs.append(["s", self.put_state(blob[p : p + n - 8]), n - 8])
                        p += n - 8
            if p != size:
                raise ValueError(f"{name}: appendix walk ended at {p}, file is {size}")

        man = {
            "name": name,
            "size": size,
            "sha256": original,
            "tokens": info["tokens"]["n_text_tokens"],
            "checkpoints": ck["count"] if ck else 0,
            "layout": info["fingerprint"][0],
            "segments": segs,
        }
        json.dump(man, open(os.path.join(self.manifest_dir, name + ".json"), "w"))
        return man

    # -- restore -----------------------------------------------------------
    def _readers(self):
        return open(self.chunk_pack, "rb"), open(self.state_pack, "rb")

    def iter_node(self, man: dict):
        cf, sf = self._readers()
        try:
            for kind, key, n in man["segments"]:
                if kind == "c":
                    off, ln = self.chunks[key]
                    if ln != n:
                        raise ValueError(f"chunk length mismatch in {man['name']}")
                    cf.seek(off)
                    b = cf.read(n)
                    if len(b) != n:
                        raise ValueError(f"short chunk read in {man['name']}")
                else:
                    off, lens, total = self.states[key]
                    if total != n:
                        raise ValueError(f"state length mismatch in {man['name']}")
                    pos = off
                    planes = []
                    for L in lens:
                        sf.seek(pos)
                        planes.append(zstd.ZstdDecompressor().decompress(sf.read(L)))
                        pos += L
                    b = bytearray(n)
                    for i in range(4):
                        b[i::4] = planes[i]
                    b = bytes(b)
                yield b
        finally:
            cf.close()
            sf.close()

    def hash_node(self, man: dict) -> str:
        h = hashlib.sha256()
        for b in self.iter_node(man):
            h.update(b)
        return h.hexdigest()

    def restore(self, man: dict, out_path: str) -> str:
        h = hashlib.sha256()
        with open(out_path, "wb") as out:
            for b in self.iter_node(man):
                out.write(b)
                h.update(b)
        return h.hexdigest()

    def manifests(self) -> list[dict]:
        out = []
        for fn in sorted(os.listdir(self.manifest_dir)):
            if fn.endswith(".json"):
                out.append(json.load(open(os.path.join(self.manifest_dir, fn))))
        return out


# ---------------------------------------------------------------- commands


def cmd_ingest(args):
    files = sorted(
        f for f in os.listdir(args.files) if f.endswith(".bin") and f.startswith("prefix-")
    )
    if args.only:
        files = [f for f in files if args.only in f]
    if not files:
        raise SystemExit("no slot files matched")
    store = SlotStore(args.store, create=True)
    t0 = time.time()
    total_logical = 0
    for i, fn in enumerate(files, 1):
        man = store.ingest(os.path.join(args.files, fn), fn)
        total_logical += man["size"]
        print(
            f"  [{i:2d}/{len(files)}] {fn[:52]:52s} {man['size'] / 1e6:7.1f} MB "
            f"ckpt={man['checkpoints']:2d}  {time.time() - t0:5.0f}s",
            flush=True,
        )
    store.save_index()
    store.close()
    stored = os.path.getsize(store.chunk_pack) + os.path.getsize(store.state_pack)
    man_bytes = sum(
        os.path.getsize(os.path.join(store.manifest_dir, f)) for f in os.listdir(store.manifest_dir)
    )
    print(f"\nfiles      {len(files)}")
    print(f"logical    {total_logical / 1e9:.3f} GB")
    print(
        f"chunks     {store.logical_chunk / 1e9:.3f} GB -> {store.stored_chunk / 1e9:.3f} GB "
        f"({len(store.chunks)} unique)"
    )
    print(
        f"states     {store.logical_state / 1e9:.3f} GB -> {store.stored_state / 1e9:.3f} GB "
        f"({len(store.states)} unique)"
    )
    print(f"manifests  {man_bytes / 1e6:.2f} MB")
    print(f"store      {stored / 1e9:.3f} GB  ({(stored + man_bytes) / 1e9:.3f} GB with manifests)")
    print(f"saved      {100 * (1 - (stored + man_bytes) / total_logical):.1f}%")
    print(f"ingest     {time.time() - t0:.0f}s")


def cmd_verify(args):
    store = SlotStore(args.store).load()
    mans = store.manifests()
    if args.only:
        mans = [m for m in mans if args.only in m["name"]]
    t0 = time.time()
    ok, bad = 0, []
    for m in mans:
        got = store.hash_node(m)
        if got == m["sha256"]:
            ok += 1
            print(f"  OK    {m['name'][:52]:52s} {m['size'] / 1e6:7.1f} MB", flush=True)
        else:
            bad.append((m["name"], m["sha256"], got))
            print(
                f"  FAIL  {m['name'][:52]:52s} want {m['sha256'][:16]} got {got[:16]}", flush=True
            )
    print(f"\n{ok}/{len(mans)} rebuilt byte-identically in {time.time() - t0:.1f}s")
    if bad:
        raise SystemExit(1)


def cmd_restore(args):
    store = SlotStore(args.store).load()
    path = os.path.join(store.manifest_dir, args.name + ".json")
    if not os.path.exists(path):
        cands = [m["name"] for m in store.manifests() if args.name in m["name"]]
        raise SystemExit("no such node. candidates:\n  " + "\n  ".join(cands[:20]))
    man = json.load(open(path))
    t0 = time.time()
    got = store.restore(man, args.out)
    dt = time.time() - t0
    if got != man["sha256"]:
        raise SystemExit(f"RESTORE MISMATCH: want {man['sha256']} got {got}")
    print(f"restored {man['name']} -> {args.out}")
    print(f"  {man['size'] / 1e6:.1f} MB, sha256 verified, {dt * 1000:.0f} ms")


def cmd_list(args):
    store = SlotStore(args.store).load()
    print(f"{'tokens':>7} {'ckpt':>4} {'size MB':>9}  name")
    for m in sorted(store.manifests(), key=lambda m: m["tokens"]):
        print(f"{m['tokens']:7d} {m['checkpoints']:4d} {m['size'] / 1e6:9.1f}  {m['name']}")


def cmd_stats(args):
    store = SlotStore(args.store).load()
    mans = store.manifests()
    logical = sum(m["size"] for m in mans)
    states = sum(n for m in mans for k, _, n in m["segments"] if k == "s")
    chunks = sum(n for m in mans for k, _, n in m["segments"] if k == "c")
    stored = os.path.getsize(store.chunk_pack) + os.path.getsize(store.state_pack)
    man_bytes = sum(
        os.path.getsize(os.path.join(store.manifest_dir, f)) for f in os.listdir(store.manifest_dir)
    )
    print(f"nodes       {len(mans)}")
    print(f"logical     {logical / 1e9:.3f} GB   (state {states / 1e9:.3f}, kv {chunks / 1e9:.3f})")
    print(f"stored      {stored / 1e9:.3f} GB   ({(stored + man_bytes) / 1e9:.3f} with manifests)")
    print(f"saved       {100 * (1 - (stored + man_bytes) / logical):.1f}%")
    print(f"chunks      {len(store.chunks)} unique")
    print(f"states      {len(store.states)} unique")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", default=DEFAULT_STORE, help="store directory")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="ingest slot files")
    p.add_argument("--files", default=DEFAULT_FILES, help="slot-file directory")
    p.add_argument("--only", help="only names containing this substring")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("verify", help="rebuild every node in memory and check its hash")
    p.add_argument("--only", help="only names containing this substring")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("restore", help="rebuild one node to a file")
    p.add_argument("name")
    p.add_argument("out")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("list", help="list nodes")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("stats", help="store size and dedup summary")
    p.set_defaults(func=cmd_stats)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
