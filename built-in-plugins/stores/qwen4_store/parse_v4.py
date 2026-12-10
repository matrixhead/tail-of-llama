#!/usr/bin/env python3
"""
parse_v4.py - reader for llama.cpp sequence-state files, with focus on the
Qwen4-35B-A3B (qwen4exp) v4 slot files in this store.

The format is defined by llama-qwen4:
  src/llama-context.cpp        state_seq_save_file / state_seq_read_data
  src/llama-kv-cache.cpp       llama_kv_cache::state_write{,_meta,_data}
  src/llama-memory-recurrent.cpp state_write{,_meta,_data}
  src/llama-memory-hybrid{,-idx}.cpp  section order
  tools/server/server-context.cpp   SCKP checkpoint appendix

The parser walks the whole file (or a checkpoint payload) to exact EOF.  It
only reads headers; tensor payloads are skipped with seek(), so it is cheap on
multi-hundred-MB files.

Usage:
  ./parse_v4.py FILE [FILE...]           human readable
  ./parse_v4.py --json FILE               one JSON object
  ./parse_v4.py --fingerprint FILE        just the layout fingerprint
"""

import argparse
import hashlib
import json
import os
import struct
import sys

# ---------------------------------------------------------------------------
# constants

MAGIC_SEQ = 0x67677371  # "qsgg"  LLAMA_STATE_SEQ_MAGIC
IO_MAGIC = 0xAF143CD8  # llama_context::io_magic (in-memory seq state)
SCKP_MAGIC = 0x504B4353  # "SCKP"  slot checkpoint appendix
SERVER_TOKENS_VERSION = 1

GGML_TYPE = {
    0: "f32",
    1: "f16",
    2: "q4_0",
    3: "q4_1",
    4: "q4_2",
    5: "q4_3",
    6: "q5_0",
    7: "q5_1",
    8: "q8_0",
    9: "q8_1",
    10: "q2_k",
    11: "q3_k",
    12: "q4_k",
    13: "q5_k",
    14: "q6_k",
    15: "q8_k",
    16: "iq2_xxs",
    17: "iq2_xs",
    18: "iq3_xxs",
    19: "iq1_s",
    20: "iq4_nl",
    21: "iq3_s",
    22: "iq2_s",
    23: "iq4_xs",
    24: "i8",
    25: "i16",
    26: "i32",
    27: "i64",
    28: "f64",
    29: "iq1_m",
    30: "bf16",
    31: "q4_0_4_4",
    32: "q4_0_4_8",
    33: "q4_0_8_8",
    34: "tq1_0",
    35: "tq2_0",
    36: "iq4_nl_4_4",
    37: "iq4_nl_4_8",
    38: "iq4_nl_8_8",
    39: "mxfp4",
    40: "q1_0",
}

VALID_TYPES = set(GGML_TYPE)


def tname(t):
    return GGML_TYPE.get(t, "type%d" % t)


class ParseError(Exception):
    pass


class Reader:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.size = os.fstat(self.f.fileno()).st_size
        self.pos = 0

    def close(self):
        self.f.close()

    def tell(self):
        return self.pos

    def seek(self, p):
        if p < 0 or p > self.size:
            raise ParseError("seek out of range: %d (size %d)" % (p, self.size))
        self.f.seek(p)
        self.pos = p

    def skip(self, n):
        if n < 0:
            raise ParseError("negative skip")
        p = self.pos + n
        if p > self.size:
            raise ParseError("skip past EOF: %d > %d" % (p, self.size))
        self.f.seek(p)
        self.pos = p

    def read(self, n):
        if self.pos + n > self.size:
            raise ParseError("read past EOF")
        b = self.f.read(n)
        if len(b) != n:
            raise ParseError("short read")
        self.pos += n
        return b

    def u32(self):
        return struct.unpack("<I", self.read(4))[0]

    def i32(self):
        return struct.unpack("<i", self.read(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.read(8))[0]

    def i64(self):
        return struct.unpack("<q", self.read(8))[0]

    def peek_u32(self, at=None):
        p = self.pos if at is None else at
        if p + 4 > self.size:
            return None
        return struct.unpack("<I", os.pread(self.f.fileno(), 4, p))[0]

    def peek_u64(self, at=None):
        p = self.pos if at is None else at
        if p + 8 > self.size:
            return None
        return struct.unpack("<Q", os.pread(self.f.fileno(), 8, p))[0]

    def sha256(self):
        h = hashlib.sha256()
        p = self.pos
        self.f.seek(0)
        while True:
            b = self.f.read(1 << 20)
            if not b:
                break
            h.update(b)
        self.f.seek(p)
        return h.hexdigest()


# ---------------------------------------------------------------------------
# token block (server_tokens::serialize)


def parse_tokens(r):
    """Returns dict.  The token block is length-delimited by n_token_words."""
    n_words = r.u32()
    if 4 * n_words > r.size - r.tell():
        raise ParseError("token block does not fit: %d words" % n_words)
    start = r.tell()
    words = struct.unpack("<%di" % n_words, r.read(4 * n_words))
    info = {
        "n_token_words": n_words,
        "n_text_tokens": None,
        "server_tokens_version": None,
        "media_keys": 0,
    }
    if n_words >= 1 and words[0] == -1:
        info["format"] = "server_tokens"
        if n_words >= 2:
            info["server_tokens_version"] = words[1]
        if n_words >= 3:
            info["n_text_tokens"] = words[2]
            k = 3
            info["first_tokens"] = list(words[k : k + 6])
            k += max(0, words[2])
            if k < n_words:
                info["media_keys"] = words[k]
    else:
        info["format"] = "plain_token_list"
        info["n_text_tokens"] = n_words
        info["first_tokens"] = list(words[:6])
    info["bytes"] = 4 + 4 * n_words
    info["token_start"] = start
    return info


# ---------------------------------------------------------------------------
# KV cache section  (llama_kv_cache::state_write)


def parse_kv(r, version, ext_bytes, v_layers, label):
    """Parse one llama_kv_cache state section.

    v_layers: number of V tensors to expect (n_layer for an attention cache,
              0 for the QSA indexer cache).
    """
    t0 = r.tell()
    n_stream = r.u32()
    if n_stream > 64:
        raise ParseError("implausible n_stream %d" % n_stream)
    streams = []
    for s in range(n_stream):
        cc = r.u32()
        if cc > (1 << 24):
            raise ParseError("implausible cell count %d" % cc)
        if 8 + cc * (8 + ext_bytes) > r.size - r.tell():
            raise ParseError("cell meta of %d cells does not fit" % cc)
        rec = {"stream": s, "n_cells": cc}
        if cc == 0:
            streams.append(rec)
            continue
        cells = []
        for i in range(cc):
            pos = r.i32()
            nseq = r.u32()
            if nseq > 64:
                raise ParseError("implausible n_seq_id %d" % nseq)
            ext = None
            if ext_bytes:
                ext = struct.unpack("<3i", r.read(ext_bytes))
            seqs = [r.i32() for _ in range(nseq)]
            if len(cells) < 8:
                cells.append({"pos": pos, "n_seq_id": nseq, "ext": ext, "seq": seqs})
        rec["cells_first"] = cells[:4]
        rec["cells_last"] = cells[-2:]
        rec["cell_meta_bytes"] = 8 + ext_bytes + 4  # pos,n_seq_id,ext,one seq_id
        if not cells:
            raise ParseError("no cells")
        # sanity: ext.tok should be a plausible token id for text cells
        if ext_bytes == 12:
            toks = [c["ext"][2] for c in cells[:8]]
            if any(t < -1 or t > (1 << 24) for t in toks):
                raise ParseError("cell ext does not look like token ids")

        v_trans = r.u32()
        n_layer = r.u32()
        if n_layer > 1024:
            raise ParseError("implausible KV n_layer %d" % n_layer)
        n_rot_k = n_rot_v = None
        if version >= 4:
            n_rot_k = r.u32()
            n_rot_v = r.u32()
        rec.update(
            {
                "v_trans": v_trans,
                "n_layer": n_layer,
                "n_rot_k": n_rot_k,
                "n_rot_v": n_rot_v,
                "k": [],
                "v": [],
            }
        )
        for il in range(n_layer):
            t = r.i32()
            row = r.u64()
            if t not in VALID_TYPES or row == 0 or row > (16 << 20):
                raise ParseError("bad K tensor header %d/%d at %d" % (t, row, r.tell() - 12))
            rec["k"].append({"type": t, "type_name": tname(t), "row": row})
            r.skip(cc * row)
        if v_layers:
            if n_layer != v_layers:
                raise ParseError("expected %d V layers, cache has %d" % (v_layers, n_layer))
            if v_trans == 0:
                for il in range(n_layer):
                    t = r.i32()
                    row = r.u64()
                    if t not in VALID_TYPES or row == 0 or row > (16 << 20):
                        raise ParseError("bad V tensor header %d/%d" % (t, row))
                    rec["v"].append({"type": t, "type_name": tname(t), "row": row})
                    r.skip(cc * row)
            else:
                for il in range(n_layer):
                    t = r.i32()
                    el = r.u32()
                    nembd = r.u32()
                    if t not in VALID_TYPES:
                        raise ParseError("bad V type %d" % t)
                    rec["v"].append(
                        {
                            "type": t,
                            "type_name": tname(t),
                            "row": el * nembd,
                            "size_el": el,
                            "n_embd": nembd,
                            "transposed": True,
                        }
                    )
                    r.skip(cc * el * nembd)
        streams.append(rec)
    # tensor summary: group identical (type, row) across layers
    for rec in streams:
        if rec.get("n_cells", 0) == 0:
            continue
        for name in ("k", "v"):
            groups = {}
            for t in rec.get(name, []):
                groups.setdefault((t["type"], t["row"]), 0)
                groups[(t["type"], t["row"])] += 1
            rec[name + "_summary"] = [
                {"count": c, "type": ty, "type_name": tname(ty), "row": r}
                for (ty, r), c in sorted(groups.items())
            ]
    return {
        "label": label,
        "offset": t0,
        "bytes": r.tell() - t0,
        "n_stream": n_stream,
        "streams": streams,
    }


# ---------------------------------------------------------------------------
# recurrent section (llama_memory_recurrent::state_write)


def parse_recurrent(r, label, ple_hint=None):
    t0 = r.tell()
    cc = r.u32()
    if cc > (1 << 20):
        raise ParseError("implausible recurrent cell count %d" % cc)
    cells = []
    for i in range(cc):
        pos = r.i32()
        nseq = r.u32()
        if nseq > 64:
            raise ParseError("implausible recurrent n_seq_id %d" % nseq)
        seqs = [r.i32() for _ in range(nseq)]
        if len(cells) < 8:
            cells.append({"pos": pos, "n_seq_id": nseq, "seq": seqs})
    s_trans = r.u32()
    n_layer = r.u32()
    if s_trans != 0:
        raise ParseError("s_trans != 0 not handled")
    if n_layer == 0 or n_layer > 512:
        raise ParseError("implausible recurrent n_layer %d" % n_layer)

    entries = []  # (kind, type, row, file_offset, data_bytes)
    row_groups = []
    while True:
        here = r.tell()
        t = r.peek_u32()
        if t is None or t not in VALID_TYPES:
            break
        row = r.peek_u64(here + 4)
        if row is None or row == 0 or row > (64 << 20):
            break
        # tensor entries appear in at most two row-size groups (R then S); a
        # third distinct row size means we have run into the next section.
        if row not in row_groups:
            if len(row_groups) >= 2:
                break
            row_groups.append(row)
        r.i32()
        r.u64()
        r.skip(cc * row)
        entries.append(
            {"kind": "tensor", "type": t, "row": row, "offset": here, "bytes": 12 + cc * row}
        )
        # optional PLE conv-history row: a bare u64 row size with no type word
        nxt = r.peek_u32()
        if nxt is not None and nxt not in VALID_TYPES:
            prow = r.u64()
            if prow > (64 << 20):
                raise ParseError("implausible PLE row %d" % prow)
            r.skip(cc * prow)
            entries.append(
                {"kind": "ple", "row": prow, "offset": here + 12 + cc * row, "bytes": 8 + cc * prow}
            )

    tensors = [e for e in entries if e["kind"] == "tensor"]
    ples = [e for e in entries if e["kind"] == "ple"]
    if not row_groups:
        raise ParseError("no recurrent tensors")
    r_row = row_groups[0]
    s_row = row_groups[1] if len(row_groups) > 1 else None
    n_r = sum(1 for e in tensors if e["row"] == r_row)
    n_s = sum(1 for e in tensors if e["row"] == s_row) if s_row is not None else 0

    r_groups = {}
    s_groups = {}
    for e in tensors:
        if e["row"] == r_row:
            r_groups[(e["type"], e["row"])] = r_groups.get((e["type"], e["row"]), 0) + 1
        elif s_row is not None and e["row"] == s_row:
            s_groups[(e["type"], e["row"])] = s_groups.get((e["type"], e["row"]), 0) + 1
    p_groups = {}
    for e in ples:
        p_groups[(e.get("type", 0), e["row"])] = p_groups.get((e.get("type", 0), e["row"]), 0) + 1
    return {
        "label": label,
        "offset": t0,
        "bytes": r.tell() - t0,
        "cell_meta_bytes": 8,  # pos + n_seq_id (seq_id != -1); +4 if rs_replay
        "tensors": (
            [
                {"name": "R", "count": c, "type": ty, "type_name": tname(ty), "row": ro}
                for (ty, ro), c in sorted(r_groups.items())
            ]
            + [
                {"name": "PLE", "count": c, "type": ty, "type_name": tname(ty), "row": ro}
                for (ty, ro), c in sorted(p_groups.items())
            ]
            + [
                {"name": "S", "count": c, "type": ty, "type_name": tname(ty), "row": ro}
                for (ty, ro), c in sorted(s_groups.items())
            ]
        ),
        "n_cells": cc,
        "cells_first": cells[:4],
        "cells_last": cells[-2:],
        "s_trans": s_trans,
        "n_layer": n_layer,
        "n_r": n_r,
        "n_s": n_s,
        "r_type": [e["type"] for e in tensors if e["row"] == r_row][:1],
        "r_row": r_row,
        "s_type": [e["type"] for e in tensors if e["row"] == s_row][:1] if s_row else [],
        "s_row": s_row,
        "ple": ples,
        "entries": entries,
    }


# ---------------------------------------------------------------------------
# one state payload: kv? recurrent? kv(idx)?


def parse_state(r, end, version, ext_bytes, allow_attn, attn_v=10):
    """Parse a full state payload and return the first alternative that ends at
    exactly `end`.  Raises ParseError if none does."""
    alts = []
    if allow_attn:
        alts.append("attn+recr+idx")
        alts.append("attn+recr")
    alts.append("recr")
    errors = []
    for alt in alts:
        save = r.tell()
        try:
            out = {"layout": alt, "sections": []}
            if allow_attn and alt != "recr":
                attn = parse_kv(r, version, ext_bytes, attn_v, "attn_kv")
                out["sections"].append(attn)
                out["attn"] = attn
            rec = parse_recurrent(r, "recurrent")
            out["sections"].append(rec)
            out["recurrent"] = rec
            if alt.endswith("+idx"):
                idx = parse_kv(r, version, ext_bytes, 0, "idx_kv")
                out["sections"].append(idx)
                out["idx"] = idx
            if r.tell() != end:
                raise ParseError("stopped at %d, expected %d" % (r.tell(), end))
            out["bytes"] = end - save
            return out
        except ParseError as e:
            errors.append("%s: %s" % (alt, e))
            r.seek(save)
    raise ParseError("no alternative matched: " + " | ".join(errors))


# ---------------------------------------------------------------------------
# SCKP checkpoint appendix


def parse_checkpoints(r, version=4, ext_bytes=12, attn_v=10):
    t0 = r.tell()
    magic = r.u32()
    if magic != SCKP_MAGIC:
        raise ParseError("not SCKP")
    version = r.u32()
    count = r.u32()
    out = {"offset": t0, "version": version, "count": count, "records": []}
    for i in range(count):
        n_tokens = r.i64()
        pos_min = r.i32()
        pos_max = r.i32()
        rec = {"n_tokens": n_tokens, "pos_min": pos_min, "pos_max": pos_max, "buffers": []}
        for name in ("tgt", "dft", "spec"):
            n = r.u64()
            if n > 16 << 30:
                raise ParseError("implausible checkpoint buffer %d" % n)
            payload_off = r.tell()
            if n == 0:
                rec["buffers"].append({"name": name, "bytes": 0})
                continue
            m = r.u32()
            seq_id = r.i32()
            if m != IO_MAGIC:
                raise ParseError("checkpoint buffer has no io magic")
            sub = parse_state(
                r, payload_off + n, version, ext_bytes, allow_attn=True, attn_v=attn_v
            )
            rec["buffers"].append(
                {
                    "name": name,
                    "bytes": n,
                    "seq_id": seq_id,
                    "layout": sub["layout"],
                    "sections": [
                        {"label": s["label"], "bytes": s["bytes"], "n_cells": s.get("n_cells")}
                        for s in sub["sections"]
                    ],
                }
            )
        out["records"].append(rec)
    out["bytes"] = r.tell() - t0
    return out


# ---------------------------------------------------------------------------
# top level


def parse_file(path, version_hint=None, do_sha=True, ext_bytes=12, attn_v=10):
    r = Reader(path)
    info = {"path": path, "size": r.size}
    magic = r.u32()
    version = r.u32()
    info["magic"] = "0x%08x" % magic
    info["magic_ok"] = magic == MAGIC_SEQ
    info["version"] = version
    if magic != MAGIC_SEQ:
        raise ParseError("bad magic")
    if version_hint is not None and version != version_hint:
        raise ParseError("version %d != %d" % (version, version_hint))
    tok = parse_tokens(r)
    info["tokens"] = tok
    state_off = r.tell()
    info["state_offset"] = state_off

    # main state ends either at EOF or at the SCKP appendix.  Try the exact
    # EOF grammar first; on failure, re-parse with the appendix grammar.
    try:
        main = parse_state(r, r.size, version, ext_bytes, allow_attn=True, attn_v=attn_v)
        info["main"] = main
        info["checkpoints"] = None
    except ParseError:
        # find the SCKP magic by walking the main state with a relaxed end:
        # parse sections without the exact-end check, then look at the tail.
        main, ckpt = parse_main_with_appendix(r, version, ext_bytes, attn_v)
        info["main"] = main
        info["checkpoints"] = ckpt
    info["sections"] = []
    for s in info["main"]["sections"]:
        info["sections"].append({"label": s["label"], "bytes": s["bytes"], "offset": s["offset"]})
    if info.get("checkpoints"):
        info["sections"].append(
            {
                "label": "checkpoints",
                "bytes": info["checkpoints"]["bytes"],
                "offset": info["checkpoints"]["offset"],
            }
        )
    info["total"] = sum(s["bytes"] for s in info["sections"]) + state_off
    info["exact_eof"] = info["total"] == r.size
    info["sha256"] = r.sha256() if do_sha else None
    info["fingerprint"] = fingerprint(info)
    r.close()
    return info


def parse_main_with_appendix(r, version, ext_bytes, attn_v=10):
    """Parse a main state whose end is followed by an SCKP appendix."""

    # The main state is a concatenation of sections.  Parse greedily and stop
    # when the next 4 bytes are the SCKP magic.
    def at_sckp():
        p = r.tell()
        if p + 4 > r.size:
            return False
        m = r.peek_u32()
        return m == SCKP_MAGIC

    # walk by trying section parses; attn first
    start = r.tell()
    sections = []
    attn = parse_kv(r, version, ext_bytes, attn_v, "attn_kv")
    sections.append(attn)
    rec = parse_recurrent(r, "recurrent")
    sections.append(rec)
    # optional idx
    if not at_sckp():
        save = r.tell()
        try:
            idx = parse_kv(r, version, ext_bytes, 0, "idx_kv")
            if not at_sckp():
                raise ParseError("idx did not end at SCKP")
            sections.append(idx)
        except ParseError:
            r.seek(save)
    main = {
        "layout": "attn+recr" + ("+idx" if len(sections) == 3 else ""),
        "sections": sections,
        "attn": attn,
        "recurrent": rec,
        "bytes": r.tell() - start,
    }
    if len(sections) == 3:
        main["idx"] = sections[2]
    ckpt = parse_checkpoints(r, version, ext_bytes, attn_v)
    return main, ckpt


def fingerprint(info):
    """Layout-only fingerprint: no token counts, no cell counts, no offsets.

    main_fp identifies the main-state grammar; file_fp additionally covers the
    SCKP appendix (checkpoint count and payload grammar)."""
    m = info["main"]
    parts = ["v%d" % info["version"], "tok:" + info["tokens"]["format"]]
    for s in m["sections"]:
        if s["label"] == "recurrent":
            rtypes = sorted(
                set(
                    e["type"]
                    for e in s["entries"]
                    if e["kind"] == "tensor" and e["row"] == s["r_row"]
                )
            )
            stypes = sorted(
                set(
                    e["type"]
                    for e in s["entries"]
                    if e["kind"] == "tensor" and e["row"] == s["s_row"]
                )
            )
            parts.append(
                "recr:nl=%d,R=%d/%s/%s,S=%d/%s/%s,p=%d"
                % (
                    s["n_layer"],
                    s["n_r"],
                    rtypes,
                    s["r_row"],
                    s["n_s"],
                    stypes,
                    s["s_row"],
                    len(s["ple"]),
                )
            )
        else:
            st = s["streams"][0]
            ktypes = sorted(set((t["type"], t["row"]) for t in st["k"]))
            vtypes = sorted(set((t["type"], t["row"]) for t in st["v"]))
            parts.append(
                "%s:ns=%d,nl=%d,rot=%s/%s,K=%s,V=%s"
                % (
                    s["label"],
                    s["n_stream"],
                    st["n_layer"],
                    st.get("n_rot_k"),
                    st.get("n_rot_v"),
                    ktypes,
                    vtypes,
                )
            )
    main_text = "|".join(parts)
    full_text = main_text
    variant = "main"
    if info.get("checkpoints"):
        c = info["checkpoints"]
        ck = []
        for rec in c["records"]:
            for b in rec["buffers"]:
                if b["bytes"]:
                    ck.append("%s:%s" % (b["name"], b["layout"]))
        full_text += "|ckpt=%d" % c["count"]
        if ck:
            full_text += "|ckbuf=" + ",".join(sorted(set(ck)))
        variant = "main+ckpt%d" % c["count"]
    return (
        hashlib.sha256(main_text.encode()).hexdigest()[:16],
        hashlib.sha256(full_text.encode()).hexdigest()[:16],
        full_text,
        variant,
    )


# ---------------------------------------------------------------------------


def fmt(n):
    if n >= 1 << 20:
        return "%.3f MB" % (n / (1 << 20))
    if n >= 1 << 10:
        return "%.1f KB" % (n / (1 << 10))
    return "%d B" % n


def print_info(info):
    print("file      : %s" % info["path"])
    print("size      : %d (%s)" % (info["size"], fmt(info["size"])))
    print("sha256    : %s" % info["sha256"])
    print("magic/ver : %s v%d" % (info["magic"], info["version"]))
    t = info["tokens"]
    print(
        "tokens    : %s, words=%d, text_tokens=%s, media_keys=%d, block=%s"
        % (t["format"], t["n_token_words"], t["n_text_tokens"], t["media_keys"], fmt(t["bytes"]))
    )
    print("layout    : %s" % info["main"]["layout"])
    for s in info["main"]["sections"]:
        print(
            "  section %-10s off=%-10d size=%-12s (%d)"
            % (s["label"], s["offset"], fmt(s["bytes"]), s["bytes"])
        )
        if s["label"] == "recurrent":
            print(
                "    n_cells=%d cell_meta=%dB n_layer=%d R=%d x %s row (%s) S=%d x %s row (%s) ple=%d"
                % (
                    s["n_cells"],
                    s["cell_meta_bytes"],
                    s["n_layer"],
                    s["n_r"],
                    fmt(s["r_row"]),
                    s["r_type"],
                    s["n_s"],
                    fmt(s["s_row"]),
                    s["s_type"],
                    len(s["ple"]),
                )
            )
            print("    first cells: %s" % (s["cells_first"],))
        else:
            for st in s["streams"]:
                if st["n_cells"] == 0:
                    print("    stream %d: empty (n_cells=0)" % st["stream"])
                    continue
                print(
                    "    stream %d: n_cells=%d cell_meta=%dB v_trans=%d n_layer=%d n_rot_k=%s n_rot_v=%s"
                    % (
                        st["stream"],
                        st["n_cells"],
                        st.get("cell_meta_bytes", 0),
                        st["v_trans"],
                        st["n_layer"],
                        st.get("n_rot_k"),
                        st.get("n_rot_v"),
                    )
                )
                for name in ("k", "v"):
                    if st.get(name + "_summary"):
                        print(
                            "      %s: %s"
                            % (
                                name.upper(),
                                ", ".join(
                                    "%dx %s/%dB" % (x["count"], x["type_name"], x["row"])
                                    for x in st[name + "_summary"]
                                ),
                            )
                        )
    if info.get("checkpoints"):
        c = info["checkpoints"]
        print(
            "  section checkpoints off=%d size=%s count=%d"
            % (c["offset"], fmt(c["bytes"]), c["count"])
        )
        for i, rec in enumerate(c["records"]):
            print(
                "    ckpt %d: n_tokens=%d pos=%d..%d"
                % (i, rec["n_tokens"], rec["pos_min"], rec["pos_max"])
            )
            for b in rec["buffers"]:
                if b["bytes"]:
                    print(
                        "      %-4s %-12s %12d  %s"
                        % (
                            b["name"],
                            b["layout"],
                            b["bytes"],
                            ", ".join("%s=%d" % (x["label"], x["bytes"]) for x in b["sections"]),
                        )
                    )
    print("exact EOF : %s (%d / %d)" % (info["exact_eof"], info["total"], info["size"]))
    print(
        "fingerpr  : main=%s file=%s variant=%s"
        % (info["fingerprint"][0], info["fingerprint"][1], info["fingerprint"][3])
    )
    print("layout str: %s" % info["fingerprint"][2])
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fingerprint", action="store_true")
    ap.add_argument("--no-sha", action="store_true", help="skip sha256 (bulk scans)")
    ap.add_argument(
        "--ext",
        type=int,
        default=12,
        choices=[0, 4, 8, 12],
        help="llama_kv_cell_ext size in bytes (12 for M-RoPE/PLE models)",
    )
    ap.add_argument(
        "--attn-v", type=int, default=10, help="number of V tensors in the attention KV cache"
    )
    args = ap.parse_args()
    out = []
    for p in args.files:
        try:
            info = parse_file(p, do_sha=not args.no_sha, ext_bytes=args.ext, attn_v=args.attn_v)
        except ParseError as e:
            print("%s: PARSE ERROR: %s" % (p, e), file=sys.stderr)
            sys.exit(1)
        out.append(info)
        if not args.json:
            if args.fingerprint:
                print("%s\t%s\t%d" % (info["fingerprint"][0], info["sha256"], info["size"]))
            else:
                print_info(info)
    if args.json:
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
