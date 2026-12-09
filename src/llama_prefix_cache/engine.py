"""Inference engine seams for the backend behind the proxy."""

from __future__ import annotations

from abc import ABC


class Engine(ABC):  # noqa: B024 — abstract methods land with the engine API
    """Abstract inference backend."""


class LlamaEngine(Engine):
    """Inference backend served by stock llama-server."""
