from typing import Any, Optional

from procsim.branch.branch_info import BranchInfo
from procsim.cpu.cache import CacheRequest
from procsim.core.clocked import Clocked
from procsim.frontend.decode import decode_instruction
from procsim.frontend.instruction import FetchedInstruction
from procsim.isa.opcode import CONDITIONAL_BRANCH_VALUES, HALT_VALUES, Opcode
from procsim.isa.scalar import UINT32_MASK
from procsim.core.logging import debug_enabled, get_logger

log = get_logger('fetch')

INSTRUCTION_BYTES = 4

# Opcode values compared while fetching. The cached integer value avoids the
# Enum descriptor call for every fetched instruction.
_JAL = Opcode.JAL.value
_JALR = Opcode.JALR.value


class Fetch(Clocked):
    """Fetch RV32IM/RV32F/RVV instructions from the unified memory at the PC.

    Conditional branches are predicted during fetch. JAL targets are known at
    fetch time. JALR targets depend on a register value, so fetch stalls until
    the ReorderBuffer commits the JALR and redirects the PC.

    Args:
        register_file: RegisterFile to read and update the program counter.
        memory: Unified byte-addressed memory containing instructions.
        decode: Decode unit to feed fetched instructions to.
        branch_predictor: Predictor for conditional branches.
        width: Maximum number of instructions to fetch per cycle.
        instruction_cache: Optional timed L1 instruction cache.
        outstanding_requests: Maximum number of instruction cache requests that
            may be in flight at once. Values above 1 let fetch overlap several
            misses instead of serialising every line fill.
        prefetch_next_line: If True, request the next cache line whenever a new
            line is issued so sequential code hits in the cache.
    """

    memory: Any
    reg_file: Any
    decode: Any
    branch_predictor: Any
    width: int
    instruction_cache: Any
    isa: Any
    outstanding_requests: int
    prefetch_next_line: bool
    pending_fetches: list[CacheRequest]
    discarded_fetches: list[CacheRequest]
    prefetch_requests: list[CacheRequest]
    pending_fetch_valid: bool
    fetch_sequence: int
    next_pc: Optional[int]
    request_pc: Optional[int]
    stalled: bool
    stall_reason: Optional[str]
    n_instructions_fetched: int

    def __init__(self, register_file: Any, memory: Any, decode: Any,
                 branch_predictor: Any, width: int = 4,
                 instruction_cache: Any = None, isa: Any = None,
                 outstanding_requests: int = 1,
                 prefetch_next_line: bool = False) -> None:
        super().__init__()
        if outstanding_requests < 1:
            raise ValueError('outstanding_requests must be >= 1')
        self.memory = memory
        self.reg_file = register_file
        self.decode = decode
        self.branch_predictor = branch_predictor
        self.width = width
        self.instruction_cache = instruction_cache
        self.isa = isa
        self.outstanding_requests = outstanding_requests
        self.prefetch_next_line = prefetch_next_line
        self.pending_fetches = []
        self.discarded_fetches = []
        self.prefetch_requests = []
        self.pending_fetch_valid = False
        self.fetch_sequence = 0
        self.next_pc = None
        self.request_pc = None
        self.stalled = False
        self.stall_reason = None
        self.n_instructions_fetched = 0

    @property
    def pending_fetch(self) -> 'CacheRequest | None':
        """The oldest outstanding instruction cache request, if any."""
        return self.pending_fetches[0] if self.pending_fetches else None

    def operate(self) -> None:
        """Feed the Decode unit with up to width instructions."""
        self._sync_pc()
        self._drain_background_requests()
        if self.stalled:
            self.stall_reason = 'control'
            return
        self.stall_reason = None
        for _ in range(self.width):
            if self.decode.full():
                self.stall_reason = 'decode_full'
                return
            fetched = self._fetch_next()
            if fetched is None:
                return
            self.decode.feed(fetched)
            self.n_instructions_fetched += 1
            if self.stalled:
                self.stall_reason = 'control'
                return

    def trigger(self) -> None:
        pass

    def _sync_pc(self) -> None:
        if self.next_pc is None:
            self.next_pc = self.reg_file['pc']
            self.request_pc = self.next_pc

    def _drain_background_requests(self) -> None:
        for request in self.discarded_fetches[:]:
            if self.instruction_cache.complete(request):
                self.discarded_fetches.remove(request)
        for request in self.prefetch_requests[:]:
            if self.instruction_cache.complete(request):
                self.prefetch_requests.remove(request)

    def _fetch_next(self) -> Optional[FetchedInstruction]:
        """Return the next fetched instruction, or None if it cannot be fetched."""
        if self.instruction_cache is None:
            if self.next_pc is None:
                return None
            address = self.next_pc
            word = self._fetch_word(address)
            if word is None:
                self.stall_reason = 'icache'
                return None
            return self._decode_and_advance(word, address)

        self._fill_requests()
        pending_fetches = self.pending_fetches
        if not pending_fetches:
            self.stall_reason = 'icache'
            return None
        pending = pending_fetches[0]
        cache = self.instruction_cache
        if not cache.complete(pending):
            self.stall_reason = 'icache'
            return None
        del pending_fetches[0]
        address = pending.address
        if debug_enabled():
            log.debug('fetch.cache_complete', pc=address)
        word = cache.read(address, INSTRUCTION_BYTES)
        return self._decode_and_advance(word, address)

    def _fill_requests(self) -> None:
        request_pc = self.request_pc
        if request_pc is None:
            return
        cache = self.instruction_cache
        pending_fetches = self.pending_fetches
        outstanding_requests = self.outstanding_requests
        # A plain integer sequence is enough: cache identities only have to be
        # unique among the requests that are in flight.
        sequence = self.fetch_sequence
        while len(pending_fetches) < outstanding_requests:
            address = request_pc
            if address % INSTRUCTION_BYTES != 0:
                raise ValueError('instruction address 0x%x is not 4-byte '
                                 'aligned' % address)
            request = CacheRequest(sequence, address)
            sequence += 1
            self._prefetch_next_line(address)
            if not cache.request(request):
                if debug_enabled():
                    log.debug('fetch.cache_blocked', pc=address)
                self.fetch_sequence = sequence
                self.request_pc = request_pc
                return
            pending_fetches.append(request)
            self.pending_fetch_valid = True
            if debug_enabled():
                log.debug('fetch.cache_request', pc=address)
            request_pc = (address + INSTRUCTION_BYTES) & UINT32_MASK
        self.fetch_sequence = sequence
        self.request_pc = request_pc

    def _prefetch_next_line(self, address: int) -> None:
        if not self.prefetch_next_line:
            return
        line_size = getattr(self.instruction_cache, 'line_size_bytes', 0)
        if not line_size or address % line_size != 0:
            return
        request = self.instruction_cache.prefetch(
            (address + line_size) & UINT32_MASK)
        if request is not None:
            self.prefetch_requests.append(request)
            log.debug('fetch.prefetch', pc=address + line_size)

    def _decode_and_advance(self, word: int, address: int) -> FetchedInstruction:
        instruction = decode_instruction(word, address, self.isa)
        fetched = FetchedInstruction(pc=address,
                                     instruction_word=word,
                                     instruction=instruction)
        # Building the text is the expensive part; skip it when debug is off.
        if debug_enabled():
            log.debug('fetch.instruction', pc=address,
                      instruction=fetched.instruction_str)

        next_pc = (address + INSTRUCTION_BYTES) & UINT32_MASK
        if instruction.op_value in CONDITIONAL_BRANCH_VALUES:
            branch_info = self.branch_predictor.predict(instruction)
            instruction.branch_info = branch_info
            fetched.branch_info = branch_info
            next_pc = (branch_info.taken_addr if branch_info.taken
                       else branch_info.not_taken_addr)
            self.reg_file['pc'] = next_pc
            log.debug('fetch.branch_predict',
                      pc=address,
                      predicted_taken=branch_info.taken,
                      next_pc=next_pc)
            if next_pc != (address + INSTRUCTION_BYTES) & UINT32_MASK:
                self._redirect(next_pc)
            else:
                self.next_pc = next_pc
        elif instruction.op_value == _JAL:
            next_pc = (address + instruction.imm) & UINT32_MASK
            self.reg_file['pc'] = next_pc
            log.debug('fetch.jump', pc=address, target=next_pc)
            self._redirect(next_pc)
        elif instruction.op_value == _JALR:
            # The target is not known until the register is read.
            self.stalled = True
            self._discard_pending(address)
            log.debug('fetch.jalr_stall', pc=address)
        elif instruction.op_value in HALT_VALUES:
            # Stop fetching past the terminating instruction.
            self.stalled = True
            self._discard_pending(address)
            log.debug('fetch.halt_stall', pc=address)
        else:
            self.next_pc = next_pc
            self.reg_file['pc'] = next_pc
        return fetched

    def _redirect(self, program_counter: int) -> None:
        self.next_pc = program_counter
        self._discard_pending(program_counter)

    def _discard_pending(self, program_counter: Optional[int]) -> None:
        self.request_pc = program_counter
        if self.pending_fetches:
            self.discarded_fetches.extend(self.pending_fetches)
            self.pending_fetches = []
        self.pending_fetch_valid = False

    def _fetch_word(self, program_counter: int) -> Optional[int]:
        if program_counter % INSTRUCTION_BYTES != 0:
            raise ValueError('instruction address 0x%x is not 4-byte aligned'
                             % program_counter)
        if self.instruction_cache is None:
            return self.memory.read(program_counter, INSTRUCTION_BYTES)
        return self.instruction_cache.read(program_counter, INSTRUCTION_BYTES)

    def _clear(self) -> None:
        log.debug('fetch.flush',
                  pending_pc=(self.pending_fetch.address
                              if self.pending_fetch is not None else None))
        self._discard_pending(None)
        self.next_pc = None
        self.stalled = False

    def flush(self) -> None:
        self._clear()
        self.decode.flush()

    def replay(self) -> None:
        """Restart fetch while the ROB retains instructions older than a replay."""
        self._clear()
        self.decode.replay()
