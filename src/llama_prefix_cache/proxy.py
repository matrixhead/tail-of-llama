"""Reverse proxy seam between clients and a stock llama-server."""

from __future__ import annotations

from .interceptor import IncomingInterceptor, OutgoingInterceptor


class Proxy:
    """Streams requests to llama-server and responses back to the client."""

    incoming: IncomingInterceptor
    outgoing: OutgoingInterceptor
