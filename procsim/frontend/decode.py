from copy import copy
from typing import Any

from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import CONDITIONAL_BRANCH_VALUES
from procsim.core.logging import debug_enabled, get_logger
from procsim.core.pipeline_stage import PipelineStage
from procsim.isa.instruction import RiscvInstruction
from procsim.frontend.instruction import FetchedInstruction

log = get_logger('decode')


class PendingInstruction:
    """A fetched instruction and the decode cycles it still needs.

    ``remaining`` starts at ``depth * stage_latency`` and is decremented once
    per cycle, so an instruction takes exactly that many cycles to reach the
    ROB while other instructions occupy the earlier stages concurrently.
    """

    instruction: FetchedInstruction
    remaining: int

    def __init__(self, instruction: FetchedInstruction,
                 remaining: int) -> None:
        self.instruction = instruction
        self.remaining = remaining


class Decode(PipelineStage):
    """Decode RV32IM/RV32F/RVV instruction words and dispatch them to the ROB.

    The decode unit is ``depth`` pipeline stages deep and every stage takes
    ``stage_latency`` cycles. An instruction therefore spends
    ``depth * stage_latency`` cycles in decode, and a new group of up to
    ``width`` instructions leaves the pipeline once every ``stage_latency``
    cycles.
    """

    reorder_buffer: Any
    CAPACITY: int
    width: int
    isa: Any
    depth: int
    stage_latency: int
    cycles: int
    current_queue: list[PendingInstruction]
    future_queue: list[PendingInstruction]

    def __init__(self, reorder_buffer: Any, capacity: int = 32,
                 width: int = 4, isa: Any = None, depth: int = 1,
                 stage_latency: int = 1) -> None:
        super().__init__()
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        if depth < 1:
            raise ValueError('depth must be >= 1')
        if stage_latency < 1:
            raise ValueError('stage_latency must be >= 1')
        self.reorder_buffer = reorder_buffer
        self.CAPACITY = capacity
        self.width = width
        self.isa = isa
        self.depth = depth
        self.stage_latency = stage_latency
        self.cycles = 0
        self.current_queue = []
        self.future_queue = []

    @property
    def latency(self) -> int:
        """Cycles an instruction spends in the decode pipeline."""
        return self.depth * self.stage_latency

    def feed(self, instruction: FetchedInstruction) -> None:
        assert len(self.future_queue) < self.CAPACITY, 'Decode fed when full'
        self.future_queue.append(PendingInstruction(instruction, self.latency))
        # Building the text is the expensive part; skip it when debug is off.
        if debug_enabled():
            log.debug('decode.feed',
                      instruction=instruction.instruction_str,
                      queued=len(self.future_queue))

    def full(self) -> bool:
        return len(self.future_queue) == self.CAPACITY

    def operate(self) -> None:
        if self.cycles % self.stage_latency != 0:
            log.debug('decode.stalled', reason='stage_period')
            return
        n_issue = 0
        for pending in self.current_queue:
            if n_issue == self.width:
                log.debug('decode.stalled', reason='width', issued=n_issue)
                return
            if pending.remaining > 0:
                if debug_enabled():
                    log.debug(
                        'decode.wait',
                        remaining=pending.remaining,
                        instruction=pending.instruction.instruction_str)
                return
            encoded = pending.instruction
            instruction = _decode(encoded, self.isa)
            if self.reorder_buffer.full(instruction):
                if debug_enabled():
                    log.debug('decode.stalled',
                              reason='backend_full',
                              instruction=encoded.instruction_str)
                return
            if self.reorder_buffer.feed(instruction) is False:
                if debug_enabled():
                    log.debug('decode.stalled',
                              reason='register_read_ports',
                              instruction=encoded.instruction_str)
                return
            n_issue += 1
            # Dispatch is in order, so the head of the future queue is the
            # instruction just dispatched.
            del self.future_queue[0]
            if debug_enabled():
                log.debug('decode.dispatch',
                          instruction=encoded.instruction_str,
                          issued=n_issue)

    def trigger(self) -> None:
        for pending in self.future_queue:
            pending.remaining = max(0, pending.remaining - 1)
        self.cycles += 1
        self.current_queue = self.future_queue
        self.future_queue = copy(self.current_queue)

    def _clear(self) -> None:
        log.debug('decode.flush', buffered=len(self.future_queue))
        self.cycles = 0
        self.current_queue = []
        self.future_queue = []

    def flush(self) -> None:
        self._clear()
        self.reorder_buffer.flush()

    def replay(self) -> None:
        """Discard fetched instructions without flushing retained ROB entries."""
        self._clear()


def _decode(fetched: FetchedInstruction,
            isa: Any = None) -> RiscvInstruction:
    if fetched.instruction is not None:
        return fetched.instruction
    decoded = decode_instruction(fetched.instruction_word, fetched.pc, isa)
    if decoded.op.value in CONDITIONAL_BRANCH_VALUES:
        decoded.branch_info = fetched.branch_info
    return decoded
