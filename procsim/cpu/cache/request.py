from dataclasses import dataclass
from typing import Any, Optional

from procsim.cpu.cache.mshr import MSHR


@dataclass(frozen=True)
class RequestId:
    """Identity of a cache or lower-memory request.

    ``source`` names the requester, ``index`` separates concurrent requests
    from that source, and ``kind`` labels writebacks and fills.
    """

    source: str
    index: int
    kind: Optional[str] = None


class CacheRequest:
    """A byte-addressed cache or lower-memory request."""

    uid: Any
    address: int
    is_write: bool
    burst_type: str

    def __init__(self, uid: Any, address: int, is_write: bool = False,
                 burst_type: str = 'INCR') -> None:
        self.uid = uid
        self.address = address
        self.is_write = is_write
        self.burst_type = burst_type


class CacheAccess:
    uid: Any
    address: int
    is_write: bool
    remaining_latency: int
    counted: bool
    stage: str
    victim_way: Any
    victim: Any
    line_request: Any
    line_address: Any
    mshr: Optional[MSHR]

    def __init__(self, request: Any, access_latency: int,
                 counted: bool = True) -> None:
        self.uid = request.uid
        self.address = request.address
        self.is_write = request.is_write
        self.remaining_latency = access_latency
        self.counted = counted
        self.stage = 'lookup'
        self.victim_way = None
        self.victim = None
        self.line_request = None
        self.line_address = None
        self.mshr = None
