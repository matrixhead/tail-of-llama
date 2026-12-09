"""Interceptor seams for request and response handling."""

from __future__ import annotations


class IncomingInterceptor:
    """Observes traffic from the client toward llama-server."""


class OutgoingInterceptor:
    """Observes traffic from llama-server toward the client."""
