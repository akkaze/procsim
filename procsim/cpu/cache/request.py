from dataclasses import dataclass
from typing import Optional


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

    def __init__(self, uid, address, is_write=False, burst_type='INCR'):
        self.uid = uid
        self.address = address
        self.is_write = is_write
        self.burst_type = burst_type


class CacheAccess:
    def __init__(self, request, access_latency, counted=True):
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
