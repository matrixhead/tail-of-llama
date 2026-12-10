"""Client seams for talking to a running llama-server."""

from __future__ import annotations

from typing import Protocol


class Client(Protocol):
    """A client of a running llama-server."""


class GenericClient(Client):
    """Plain llama-server client."""
