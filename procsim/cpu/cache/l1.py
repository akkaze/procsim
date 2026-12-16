from typing import Any, Optional

from procsim.core.clocked import Clocked
from procsim.core.logging import debug_enabled, get_logger
from procsim.cpu.cache.mshr import MSHR
from procsim.cpu.cache.request import CacheAccess, CacheRequest, RequestId
from procsim.cpu.cache.set_associative import WORD_BYTES, SetAssociativeCache

log = get_logger('cache')


class L1Cache(Clocked):
    """Non-blocking write-allocate L1 with finite MSHRs and WRAP fills."""

    is_timed = True

    name: str
    log: Any
    backing: Any
    memory: Any
    clock: Any
    read_only: bool
    word_size_bytes: int
    cache: SetAssociativeCache
    line_size_bytes: int
    access_latency: int
    mshr_capacity: int
    accesses: dict[Any, CacheAccess]
    mshrs: dict[int, MSHR]
    n_accesses: int
    n_loads: int
    n_stores: int
    n_hits: int
    n_misses: int
    n_writebacks: int
    n_mshr_allocations: int
    n_mshr_merges: int
    n_mshr_blocked: int
    max_mshr_occupancy: int
    total_latency_cpu_cycles: int

    def __init__(self, name: str, config: dict, backing: Any, memory: Any,
                 clock: Any, read_only: bool = False) -> None:
        self.name = name
        self.log = log.bind(cache=name)
        self.backing = backing
        self.memory = memory
        self.clock = clock
        self.read_only = read_only
        self.word_size_bytes = WORD_BYTES
        self.cache = SetAssociativeCache(config, self.word_size_bytes)
        self.line_size_bytes = self.cache.words_per_line * self.word_size_bytes
        self.access_latency = config['access_latency_cycles']
        self.mshr_capacity = config.get('mshr_entries', 1)
        if self.access_latency < 0:
            raise ValueError('cache access_latency_cycles must be >= 0')
        if self.mshr_capacity < 1:
            raise ValueError('cache mshr_entries must be >= 1')
        if not read_only and config['write_policy'] != 'write_back':
            raise ValueError('L1 data cache write_policy must be write_back')

        self.accesses = {}
        self.mshrs = {}
        self.n_accesses = 0
        self.n_loads = 0
        self.n_stores = 0
        self.n_hits = 0
        self.n_misses = 0
        self.n_writebacks = 0
        self.n_mshr_allocations = 0
        self.n_mshr_merges = 0
        self.n_mshr_blocked = 0
        self.max_mshr_occupancy = 0
        self.total_latency_cpu_cycles = 0

    def __len__(self) -> int:
        return len(self.backing)

    def read(self, address: int, size: int = WORD_BYTES) -> int:
        """Return size bytes at a byte address after its critical beat arrives."""
        word_address = address - address % WORD_BYTES
        word = self._load_word(word_address)
        offset = address % WORD_BYTES
        if offset + size <= WORD_BYTES:
            return (word >> (8 * offset)) & ((1 << (8 * size)) - 1)
        high = self._load_word(word_address + WORD_BYTES)
        return ((word >> (8 * offset)) | (high << (8 * (WORD_BYTES - offset)))) \
            & ((1 << (8 * size)) - 1)

    def write(self, address: int, value: int,
              size: int = WORD_BYTES) -> None:
        """Write the low size bytes of value; accesses may span two words."""
        if self.read_only:
            raise TypeError('instruction cache is read-only')
        word_address = address - address % WORD_BYTES
        offset = address % WORD_BYTES
        if offset + size <= WORD_BYTES:
            mask = ((1 << (8 * size)) - 1) << (8 * offset)
            word = (self._load_word(word_address) & ~mask) | ((value << (8 * offset)) & mask)
            self._store_word(word_address, word)
            return
        low_bits = 8 * (WORD_BYTES - offset)
        low_mask = (1 << low_bits) - 1
        low = (self._load_word(word_address) & ~(low_mask << (8 * offset))) \
            | ((value & low_mask) << (8 * offset))
        self._store_word(word_address, low)
        high_bits = 8 * size - low_bits
        high = value >> low_bits
        high_mask = (1 << high_bits) - 1
        next = (self._load_word(word_address + WORD_BYTES) & ~high_mask) | (high & high_mask)
        self._store_word(word_address + WORD_BYTES, next)

    def request(self, instruction: Any, counted: bool = True) -> bool:
        # The L1 data cache also receives instruction objects, so the request
        # is duck typed; read each attribute once instead of per check.
        uid = instruction.uid
        if uid in self.accesses:
            if debug_enabled():
                self.log.debug('cache.request_blocked', uid=uid,
                               address=instruction.address)
            return False
        address = instruction.address
        is_write = instruction.is_write
        if self.read_only and is_write:
            raise ValueError('instruction cache cannot accept writes')
        if not 0 <= address < len(self.backing):
            raise IndexError('cache address %r out of range' % address)

        access = CacheAccess(uid, address, is_write, self.access_latency,
                             counted, issue_cycle=self.clock.n_ticks)
        self.accesses[uid] = access
        if counted:
            self.n_accesses += 1
            if is_write:
                self.n_stores += 1
            else:
                self.n_loads += 1
        if debug_enabled():
            self.log.debug('cache.request',
                           uid=access.uid,
                           address=access.address,
                           write=access.is_write,
                           access_latency=self.access_latency)
        if self.access_latency == 0:
            self._lookup(access)
        return True

    def prefetch(self, address: int) -> Optional[CacheRequest]:
        """Warm a line without counting it as a demand access.

        Returns the request to poll with :meth:`complete`, or None if the
        cache cannot accept it yet.
        """
        if not 0 <= address < len(self.backing):
            return None
        request = CacheRequest(RequestId(self.name, address, 'prefetch'),
                               address)
        if not self.request(request, counted=False):
            return None
        return request

    def complete(self, instruction: Any) -> bool:
        access = self.accesses.get(instruction.uid)
        if access is None or access.stage != 'ready':
            return False
        if access.counted:
            self.total_latency_cpu_cycles += (self.clock.n_ticks
                                              - access.issue_cycle)
        del self.accesses[access.uid]
        if debug_enabled():
            self.log.debug('cache.complete', uid=access.uid,
                           address=access.address)
        return True

    def operate(self) -> None:
        for access in list(self.accesses.values()):
            if access.stage == 'lookup':
                access.remaining_latency -= 1
                if access.remaining_latency <= 0:
                    self._lookup(access)
            elif access.stage == 'miss_wait':
                self._track_miss(access)

        for mshr in list(self.mshrs.values()):
            self._operate_mshr(mshr)

    def trigger(self) -> None:
        pass

    @property
    def hit_rate(self) -> float:
        return self.n_hits / self.n_accesses if self.n_accesses else 0.0

    @property
    def average_latency_cpu_cycles(self) -> float:
        outstanding = sum(1 for access in self.accesses.values()
                          if access.counted)
        count = self.n_accesses - outstanding
        return self.total_latency_cpu_cycles / count if count else 0.0

    @property
    def mshr_occupancy(self) -> int:
        return len(self.mshrs)

    def _load_word(self, word_address: int) -> int:
        word = self.cache.word_at(word_address)
        if word is not None:
            return word
        # Forwarding and critical-word-first reads use architectural data
        # until the remaining WRAP beats install the complete line.
        return self.backing.read(word_address, WORD_BYTES)

    def _store_word(self, word_address: int, value: int) -> None:
        line = self.cache.find(word_address)
        if line is None:
            self.backing.write(word_address, value, WORD_BYTES)
            return
        line.data[self.cache.word_offset(word_address)] = value
        line.dirty = True
        self.backing.write(word_address, value, WORD_BYTES)

    def _lookup(self, access: CacheAccess) -> None:
        line = self.cache.find(access.address)
        if line is not None:
            self.cache.touch(line)
            if access.counted:
                self.n_hits += 1
            access.stage = 'ready'
            if debug_enabled():
                self.log.debug('cache.hit', uid=access.uid,
                               address=access.address)
            return

        if access.counted:
            self.n_misses += 1
        access.line_address = self.cache.line_address(access.address)
        access.stage = 'miss_wait'
        if debug_enabled():
            self.log.debug('cache.miss', uid=access.uid, address=access.address,
                           line_address=access.line_address)
        self._track_miss(access)

    def _track_miss(self, access: CacheAccess) -> None:
        line_address = access.line_address
        mshr = self.mshrs.get(line_address)
        if mshr is not None:
            if access.uid not in mshr.waiters:
                mshr.waiters.append(access.uid)
                self.n_mshr_merges += 1
            access.mshr = mshr
            access.stage = 'waiting'
            self.log.debug('cache.mshr_merge', uid=access.uid,
                           line_address=line_address)
            return

        if len(self.mshrs) >= self.mshr_capacity:
            self.n_mshr_blocked += 1
            return
        reserved_ways = {entry.victim_way for entry in self.mshrs.values()
                         if self._set_index(entry.line_address)
                         == self._set_index(line_address)}
        victim = self.cache.select_victim(
            line_address, reserved_ways=reserved_ways)
        if victim.way is None:
            self.n_mshr_blocked += 1
            return

        self.cache.invalidate(line_address, victim.way)
        mshr = MSHR(line_address, access.address, victim.way, victim.line)
        mshr.waiters.append(access.uid)
        self.mshrs[line_address] = mshr
        access.mshr = mshr
        access.stage = 'waiting'
        self.n_mshr_allocations += 1
        self.max_mshr_occupancy = max(self.max_mshr_occupancy, len(self.mshrs))
        self.log.debug('cache.mshr_allocate', uid=access.uid,
                       line_address=line_address, victim_way=victim.way,
                       next_stage=mshr.stage)

    def _set_index(self, line_address: int) -> int:
        return (line_address // self.line_size_bytes) % self.cache.n_sets

    def _operate_mshr(self, mshr: MSHR) -> None:
        if mshr.stage == 'writeback':
            if mshr.line_request is None:
                self._start_writeback(mshr)
                return
            if not self.memory.complete(mshr.line_request):
                return
            self.n_writebacks += 1
            mshr.line_request = None
            mshr.stage = 'fill'
            self.log.debug('cache.writeback_complete',
                           line_address=mshr.line_address,
                           address=mshr.victim.address)
            return

        if mshr.line_request is None:
            self._start_fill(mshr)
            return
        self._release_critical_loads(mshr)
        if not self.memory.complete(mshr.line_request):
            return

        data = self._line_data(mshr.line_address)
        self.cache.install(mshr.line_address, mshr.victim_way, data)
        mshr.line_request = None
        for uid in mshr.waiters:
            access = self.accesses.get(uid)
            if access is not None:
                access.stage = 'ready'
        del self.mshrs[mshr.line_address]
        self.log.debug('cache.fill_complete', line_address=mshr.line_address,
                       merged=len(mshr.waiters))

    def _release_critical_loads(self, mshr: MSHR) -> None:
        for uid in mshr.waiters:
            access = self.accesses.get(uid)
            if access is None or access.stage == 'ready' or access.is_write:
                continue
            if self.memory.beat_complete(mshr.line_request, access.address):
                access.stage = 'ready'
                self.log.debug('cache.critical_beat_complete', uid=uid,
                               address=access.address)

    def _start_writeback(self, mshr: MSHR) -> None:
        request = CacheRequest(
            RequestId(self.name, mshr.line_address, 'writeback'),
            mshr.victim.address, is_write=True)
        if self.memory.request(request, size_bytes=self.line_size_bytes):
            mshr.line_request = request

    def _start_fill(self, mshr: MSHR) -> None:
        request = CacheRequest(
            RequestId(self.name, mshr.line_address, 'fill'),
            mshr.critical_address, burst_type='WRAP')
        if self.memory.request(request, size_bytes=self.line_size_bytes):
            mshr.line_request = request
            self.log.debug('cache.fill_start', line_address=mshr.line_address,
                           critical_address=mshr.critical_address,
                           burst_type=request.burst_type)

    def _line_data(self, address: int) -> list[int]:
        line_address = self.cache.line_address(address)
        return [self.backing.read(line_address + offset * self.word_size_bytes,
                                  self.word_size_bytes)
                for offset in range(self.cache.words_per_line)]
