from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SlotSelection:
    slot: int
    warm: bool


@dataclass
class _Slot:
    tokens: list[int] = field(default_factory=list)
    busy: bool = False
    last_used: int = 0


class SlotManager:
    def __init__(self, total_slots: int) -> None:
        if total_slots < 1:
            raise ValueError("total_slots must be at least 1")
        self.total_slots = total_slots
        self._slots = [_Slot() for _ in range(total_slots)]
        self._use_counter = 0
        self._available = asyncio.Event()
        self._available.set()

    def _warmest_idle(self, incoming: list[int]) -> int | None:
        best_length = 0
        matches: list[int] = []
        for index, slot in enumerate(self._slots):
            length = len(slot.tokens)
            if length == 0 or length > len(incoming) or length < best_length:
                continue
            if incoming[:length] != slot.tokens:
                continue
            if length > best_length:
                best_length = length
                matches = [index]
            else:
                matches.append(index)
        for index in matches:
            if not self._slots[index].busy:
                return index
        return None

    def _free_slot(self) -> int | None:
        idle = [index for index, slot in enumerate(self._slots) if not slot.busy]
        if not idle:
            return None
        empty = [index for index in idle if not self._slots[index].tokens]
        if empty:
            return empty[0]
        return min(idle, key=lambda index: (self._slots[index].last_used, index))

    def _reserve(self, slot: int, *, warm: bool) -> SlotSelection:
        state = self._slots[slot]
        self._use_counter += 1
        state.busy = True
        state.last_used = self._use_counter
        return SlotSelection(slot=slot, warm=warm)

    async def select(self, tokens: Sequence[int]) -> SlotSelection:
        incoming = list(tokens)
        while True:
            warm_slot = self._warmest_idle(incoming)
            if warm_slot is not None:
                return self._reserve(warm_slot, warm=True)
            free_slot = self._free_slot()
            if free_slot is not None:
                return self._reserve(free_slot, warm=False)
            self._available.clear()
            await self._available.wait()

    def update(self, slot: int, tokens: Sequence[int]) -> None:
        self._slots[slot].tokens = list(tokens)

    def clear(self) -> None:
        for slot in self._slots:
            slot.tokens = []

    def release(self, slot: int) -> None:
        self._slots[slot].busy = False
        self._available.set()
