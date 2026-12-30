from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from result import Result


@dataclass
class BackendRequest: ...


@dataclass
class BackendResponse: ...


Request = TypeVar("Request", bound=BackendRequest)
Response = TypeVar("Response", bound=BackendResponse)


class Backend(ABC, Generic[Request, Response]):
    @abstractmethod
    async def handle(self, request: Request) -> Response: ...

    @abstractmethod
    async def save(self, id: int) -> Result[str, Any]: ...

    @abstractmethod
    async def restore(self, id: int, filename: str) -> Result[None, Any]: ...
