from procsim.branch.branch_info import BranchInfo
from procsim.cpu.cache import CacheRequest, RequestId
from procsim.core.clocked import Clocked
from procsim.frontend.decode import decode_instruction
from procsim.frontend.instruction import FetchedInstruction
from procsim.isa.opcode import CONDITIONAL_BRANCHES, HALTS, Opcode
from procsim.isa.scalar import UINT32_MASK
from procsim.core.logging import get_logger

log = get_logger('fetch')

INSTRUCTION_BYTES = 4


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
    """

    def __init__(self, register_file, memory, decode, branch_predictor, width=4,
                 instruction_cache=None, isa=None):
        super().__init__()
        self.memory = memory
        self.reg_file = register_file
        self.decode = decode
        self.branch_predictor = branch_predictor
        self.width = width
        self.instruction_cache = instruction_cache
        self.isa = isa
        self.pending_fetch = None
        self.pending_fetch_valid = False
        self.fetch_sequence = 0
        self.stalled = False

    def _fetch_next(self):
        """Return the next fetched instruction, or None if it cannot be fetched."""
        if self.decode.full():
            log.debug('fetch.stalled', reason='decode_full')
            return None
        if self.stalled:
            log.debug('fetch.stalled', reason='control')
            return None

        program_counter = self.reg_file['pc']
        word = self._fetch_word(program_counter)
        if word is None:
            return None
        instruction = decode_instruction(word, program_counter, self.isa)
        fetched = FetchedInstruction(pc=program_counter,
                                     instruction_word=word,
                                     instruction=instruction)
        log.debug('fetch.instruction',
                  pc=program_counter,
                  instruction=fetched.instruction_str)

        if instruction.op in CONDITIONAL_BRANCHES:
            branch_info = self.branch_predictor.predict(instruction)
            instruction.branch_info = branch_info
            fetched.branch_info = branch_info
            target = branch_info.taken_addr if branch_info.taken else branch_info.not_taken_addr
            self.reg_file['pc'] = target
            log.debug('fetch.branch_predict',
                      pc=program_counter,
                      predicted_taken=branch_info.taken,
                      next_pc=target)
        elif instruction.op == Opcode.JAL:
            self.reg_file['pc'] = (program_counter + instruction.imm) & UINT32_MASK
            log.debug('fetch.jump',
                      pc=program_counter,
                      target=self.reg_file['pc'])
        elif instruction.op == Opcode.JALR:
            # The target is not known until the register is read.
            self.stalled = True
            log.debug('fetch.jalr_stall', pc=program_counter)
        elif instruction.op in HALTS:
            # Stop fetching past the terminating instruction.
            self.stalled = True
            log.debug('fetch.halt_stall', pc=program_counter)
        else:
            self.reg_file['pc'] = (program_counter + INSTRUCTION_BYTES) & UINT32_MASK
        return fetched

    def _fetch_word(self, program_counter):
        if program_counter % INSTRUCTION_BYTES != 0:
            raise ValueError('instruction address 0x%x is not 4-byte aligned'
                             % program_counter)
        if self.instruction_cache is None:
            return self.memory.read(program_counter, INSTRUCTION_BYTES)
        return self._cached_word(program_counter)

    def _cached_word(self, program_counter):
        if self.pending_fetch is not None:
            request = self.pending_fetch
            if not self.instruction_cache.complete(request):
                return None
            self.pending_fetch = None
            if not self.pending_fetch_valid:
                log.debug('fetch.request_flushed', pc=request.address)
                return None
            log.debug('fetch.cache_complete', pc=request.address)
            return self.instruction_cache.read(request.address, INSTRUCTION_BYTES)

        request = CacheRequest(RequestId('fetch', self.fetch_sequence),
                               program_counter)
        self.fetch_sequence += 1
        if not self.instruction_cache.request(request):
            log.debug('fetch.cache_blocked', pc=program_counter)
            return None
        log.debug('fetch.cache_request', pc=program_counter)
        if not self.instruction_cache.complete(request):
            self.pending_fetch = request
            self.pending_fetch_valid = True
            return None
        log.debug('fetch.cache_complete', pc=program_counter)
        return self.instruction_cache.read(program_counter, INSTRUCTION_BYTES)

    def operate(self):
        """Feed the Decode unit with up to width instructions."""
        for _ in range(self.width):
            fetched = self._fetch_next()
            if fetched is None:
                return
            self.decode.feed(fetched)

    def trigger(self):
        pass

    def _clear(self):
        log.debug('fetch.flush',
                  pending_pc=(self.pending_fetch.address
                              if self.pending_fetch is not None else None))
        if self.pending_fetch is not None:
            self.pending_fetch_valid = False
        self.stalled = False

    def flush(self):
        self._clear()
        self.decode.flush()

    def replay(self):
        """Restart fetch while the ROB retains instructions older than a replay."""
        self._clear()
        self.decode.replay()
