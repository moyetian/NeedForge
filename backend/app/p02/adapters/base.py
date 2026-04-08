from __future__ import annotations

from abc import ABC, abstractmethod

from ..contracts import ComplaintRecord, SourceCollectResult


class SourceAdapter(ABC):
    source_name: str
    supports_live = False

    @abstractmethod
    async def collect(self, query: str, limit: int) -> list[ComplaintRecord]:
        raise NotImplementedError

    async def collect_with_debug(self, query: str, limit: int) -> SourceCollectResult:
        return SourceCollectResult(records=await self.collect(query=query, limit=limit))
