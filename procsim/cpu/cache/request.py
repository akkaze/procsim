from typing import Any, Optional, cast

from procsim.cpu.cache.mshr import MSHR


class RequestId:
    """Identity of a cache or lower-memory request.

    ``source`` names the requester, ``index`` separates concurrent requests
    from that source, and ``kind`` labels writebacks and fills.

    The hash is computed once in the constructor: every request hashes its
    identity several times while it sits in the cache dictionaries, and the
    dataclass-generated hash re-hashed all three fields on each lookup.
    """

    source: str
    index: int
    kind: Optional[str]
    _hash: int

    def __init__(self, source: str, index: int,
                 kind: Optional[str] = None) -> None:
        self.source = source
        self.index = index
        self.kind = kind
        # Combine the fields directly: hashing a tuple allocates one object per
        # request identity, and every cache access creates one.
        self._hash = hash(source) ^ (index * 1000003) ^ hash(kind)

    def __hash__(self) -> int:
        return self._hash

    def __eq__(self, other: object) -> bool:
        if type(other) is not RequestId:
            return False
        other = cast(RequestId, other)
        return (self.source == other.source
                and self.index == other.index
                and self.kind == other.kind)

    def __repr__(self) -> str:
        return 'RequestId(%r, %r, %r)' % (self.source, self.index, self.kind)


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
    issue_cycle: int
    counted: bool
    stage: str
    victim_way: Any
    victim: Any
    line_request: Any
    line_address: Any
    mshr: Optional[MSHR]

    def __init__(self, uid: Any, address: int, is_write: bool,
                 access_latency: int, counted: bool = True,
                 issue_cycle: int = 0) -> None:
        self.uid = uid
        self.address = address
        self.is_write = is_write
        self.remaining_latency = access_latency
        self.issue_cycle = issue_cycle
        self.counted = counted
        self.stage = 'lookup'
        self.victim_way = None
        self.victim = None
        self.line_request = None
        self.line_address = None
        self.mshr = None
