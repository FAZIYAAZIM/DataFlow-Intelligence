
"""Generic repository pagination results."""

from dataclasses import dataclass
from typing import Generic, TypeVar


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class PageResult(Generic[T]):
    """Paginated database query result."""

    items: list[T]
    total: int
    limit: int
    offset: int

    @property
    def total_pages(self) -> int:
        return (
            self.total + self.limit - 1
        ) // self.limit

    @property
    def has_next(self) -> bool:
        return (
            self.offset + self.limit
        ) < self.total

    @property
    def has_previous(self) -> bool:
        return (
            self.offset > 0
            and self.total > 0
        )
