from typing import Any


class MSHR:
    """Track one outstanding cache-line fill and its merged CPU accesses."""

    line_address: int
    critical_address: int
    victim_way: Any
    victim: Any
    waiters: list[Any]
    line_request: Any
    stage: str

    def __init__(self, line_address: int, critical_address: int,
                 victim_way: Any, victim: Any) -> None:
        self.line_address = line_address
        self.critical_address = critical_address
        self.victim_way = victim_way
        self.victim = victim
        self.waiters = []
        self.line_request = None
        self.stage = 'writeback' if victim is not None and victim.dirty else 'fill'
