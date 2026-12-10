"""Storage seam for saved prefix state."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from pathlib import Path


class Store(ABC):
    """Keeps saved prefix state under one directory.

    A store is prefix-addressed: callers hand it token ids, never a hash or a
    filename, and the store decides what those ids map to. ``path`` is the
    directory the store owns; it never reads or writes outside it. Stores are
    per model and per quantization, because weights that differ share no state.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    @abstractmethod
    def save(self, prefix: Sequence[int], source: Path) -> None:
        """Store the state at ``source`` under ``prefix``.

        Idempotent: saving the same prefix again replaces the earlier state.
        The caller may delete ``source`` once this returns.
        """

    @abstractmethod
    def restore(self, prefix: Sequence[int], dest: Path) -> int | None:
        """Write the longest stored prefix of ``prefix`` to ``dest``.

        Returns the number of leading tokens the written state covers, which
        may be fewer than ``len(prefix)``: a state cannot be truncated, so the
        deepest stored prefix is restored whole and the caller prefills the
        remainder. Returns ``None`` when no stored state is a prefix of
        ``prefix``, in which case ``dest`` is left untouched.
        """


class RungStore(Store):
    """Keeps intermediate checkpoints as shared nodes, or files untouched.

    A rung is a state the slot file records at a token position inside a
    conversation, not only at its end. With ``rung_enabled`` set the store
    keeps those rungs as nodes in a prefix tree keyed by a chain hash, so two
    prompts that share a stem store that stem once and keep only their
    divergence; a request that agrees with an earlier conversation partway
    through restores the deep shared prefix instead of prefilling from the
    nearest conversation end.

    With ``rung_enabled`` cleared the store does nothing to the payload: the
    file is copied byte for byte, one file per saved prefix, and only its
    header is read so that ``restore`` can still answer prefix queries.
    """

    def __init__(self, path: Path, rung_enabled: bool = True) -> None:
        """Open a store in the directory ``path``.

        ``rung_enabled`` chooses between the shared-rung tree and the plain
        slot-file dump. It is a property of the store on disk, not of a call:
        a directory written one way is refused when opened the other way,
        since chunks and slot files cannot be told apart by inspection.
        """
        super().__init__(path)

    def save(self, prefix: Sequence[int], source: Path) -> None:
        """Store the state at ``source`` under ``prefix``.

        With rungs on, the file is split into a state per rung plus its KV,
        each rung addressed by the chain hash of the tokens up to it, so
        prefixes shared with earlier saves are stored once. With rungs off,
        ``source`` is copied unchanged and named by the chain hash of its own
        token list; nothing else is parsed.
        """
        raise NotImplementedError

    def restore(self, prefix: Sequence[int], dest: Path) -> int | None:
        """Write the longest stored prefix of ``prefix`` to ``dest``.

        Rungs make any stored checkpoint a candidate, so the match can be
        deeper than a previously saved conversation end. Without them only
        whole saved prefixes can match, and the written file is a byte copy
        of the one that was saved.
        """
        raise NotImplementedError
