from typing import Container, Optional

from procsim.cpu.cache.line import CacheLine

WORD_BYTES = 4


class CacheLookup:
    """Where an address maps; ``way`` and ``line`` are absent on a miss."""

    way: Optional[int]
    line: Optional[CacheLine]
    offset: int

    def __init__(self, way: Optional[int], line: Optional[CacheLine],
                 offset: int) -> None:
        self.way = way
        self.line = line
        self.offset = offset


class CacheVictim:
    """The way chosen for replacement and the line it currently holds."""

    way: Optional[int]
    line: Optional[CacheLine]

    def __init__(self, way: Optional[int],
                 line: Optional[CacheLine]) -> None:
        self.way = way
        self.line = line


class SetAssociativeCache:
    """Cache organization and LRU/MRU replacement, without timing."""

    word_size_bytes: int
    words_per_line: int
    n_sets: int
    associativity: int
    replacement_policy: str
    sets: list[list[Optional[CacheLine]]]
    time: int

    def __init__(self, config: dict, word_size_bytes: int = WORD_BYTES) -> None:
        size_bytes: int = config['size_bytes']
        line_size_bytes: int = config['line_size_bytes']
        associativity: int = config['associativity']
        if min(size_bytes, line_size_bytes, associativity, word_size_bytes) < 1:
            raise ValueError('cache sizes and associativity must be >= 1')
        if line_size_bytes % word_size_bytes != 0:
            raise ValueError('cache line size must be a multiple of the word size')
        if size_bytes % line_size_bytes != 0:
            raise ValueError('cache size must be a multiple of the line size')
        if line_size_bytes % WORD_BYTES != 0:
            raise ValueError('cache line size must be a multiple of 4 bytes')

        self.word_size_bytes = word_size_bytes
        self.words_per_line = line_size_bytes // word_size_bytes
        n_lines = size_bytes // line_size_bytes
        if n_lines % associativity != 0:
            raise ValueError('cache line count must be divisible by associativity')
        self.n_sets = n_lines // associativity
        if not _is_power_of_two(self.words_per_line) or not _is_power_of_two(self.n_sets):
            raise ValueError('cache words per line and set count must be powers of two')

        self.associativity = associativity
        self.replacement_policy = config['replacement_policy']
        if self.replacement_policy not in ('lru', 'mru'):
            raise ValueError('cache replacement_policy must be lru or mru')
        self.sets = [[None] * associativity for _ in range(self.n_sets)]
        self.time = 0

    def lookup(self, address: int) -> CacheLookup:
        index, tag, offset = self._split(address)
        for way, line in enumerate(self.sets[index]):
            if line is not None and line.tag == tag:
                return CacheLookup(way, line, offset)
        return CacheLookup(None, None, offset)

    def find(self, address: int) -> Optional[CacheLine]:
        """Return the cached line covering address, or None on a miss."""
        index, tag, _ = self._split(address)
        for line in self.sets[index]:
            if line is not None and line.tag == tag:
                return line
        return None

    def word_at(self, word_address: int) -> Optional[int]:
        """Return the cached word, or None when its line is not installed."""
        line = self.find(word_address)
        if line is None:
            return None
        return line.data[self.word_offset(word_address)]

    def word_offset(self, address: int) -> int:
        """Return the word index of address inside its cache line."""
        return address // self.word_size_bytes % self.words_per_line

    def touch(self, line: CacheLine) -> None:
        self.time += 1
        line.last_used = self.time

    def select_victim(self, address: int,
                      reserved_ways: Container[int] = ()) -> CacheVictim:
        index, _, _ = self._split(address)
        lines = self.sets[index]
        available = [way for way in range(self.associativity)
                     if way not in reserved_ways]
        if not available:
            return CacheVictim(None, None)
        for way in available:
            if lines[way] is None:
                return CacheVictim(way, None)
        if self.replacement_policy == 'mru':
            way = max(available, key=lambda item: _last_used(lines[item]))
        else:
            way = min(available, key=lambda item: _last_used(lines[item]))
        return CacheVictim(way, lines[way])

    def invalidate(self, address: int, way: int) -> Optional[CacheLine]:
        index, _, _ = self._split(address)
        line = self.sets[index][way]
        self.sets[index][way] = None
        return line

    def install(self, address: int, way: int, data: list[int]) -> CacheLine:
        index, tag, _ = self._split(address)
        line_address = self.line_address(address)
        line = CacheLine(line_address, tag, data, self.time + 1)
        self.time += 1
        self.sets[index][way] = line
        return line

    def get(self, address: int) -> CacheLookup:
        return self.lookup(address)

    def line_address(self, address: int) -> int:
        word = address // self.word_size_bytes
        return word // self.words_per_line * self.words_per_line * self.word_size_bytes

    def _split(self, address: int) -> tuple[int, int, int]:
        word = address // self.word_size_bytes
        line_number = word // self.words_per_line
        index = line_number % self.n_sets
        tag = line_number // self.n_sets
        offset = word % self.words_per_line
        return index, tag, offset


def _last_used(line: Optional[CacheLine]) -> int:
    return line.last_used if line is not None else 0


def _is_power_of_two(value: int) -> bool:
    return value > 0 and value & (value - 1) == 0
