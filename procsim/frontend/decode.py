from copy import copy
from dataclasses import dataclass

from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import CONDITIONAL_BRANCHES
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage
from procsim.frontend.instruction import FetchedInstruction

log = get_logger('decode')


@dataclass
class PendingInstruction:
    """A fetched instruction and the decode cycles it still needs.

    The countdown is tracked per instruction instead of per queue so that
    ``depth`` models a real N-stage decode pipeline: an instruction fed at
    cycle ``T`` becomes dispatchable ``depth`` cycles later, while the
    steady-state throughput stays at ``width`` instructions per cycle.
    """

    instruction: FetchedInstruction
    remaining: int


class Decode(PipelineStage):
    """Decode RV32IM/RV32F/RVV instruction words and dispatch them to the ROB.

    ``depth`` is the number of decode pipeline stages. Each instruction waits
    ``depth`` cycles before it can be dispatched; instructions occupy
    different stages simultaneously, so the throughput does not drop as the
    depth grows.
    """

    def __init__(self, reorder_buffer, capacity=32, width=4, isa=None, depth=1):
        super().__init__()
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        if depth < 1:
            raise ValueError('depth must be >= 1')
        self.reorder_buffer = reorder_buffer
        self.CAPACITY = capacity
        self.width = width
        self.isa = isa
        self.DELAY = depth
        self.current_queue = []
        self.future_queue = []

    def feed(self, instruction):
        assert len(self.future_queue) < self.CAPACITY, 'Decode fed when full'
        self.future_queue.append(PendingInstruction(instruction, self.DELAY))
        log.debug('decode.feed',
                  instruction=instruction.instruction_str,
                  queued=len(self.future_queue))

    def full(self):
        return len(self.future_queue) == self.CAPACITY

    def operate(self):
        n_issue = 0
        for pending in self.current_queue:
            if n_issue == self.width:
                log.debug('decode.stalled', reason='width', issued=n_issue)
                return
            if pending.remaining > 0:
                log.debug('decode.wait',
                          remaining=pending.remaining,
                          instruction=pending.instruction.instruction_str)
                return
            encoded = pending.instruction
            instruction = _decode(encoded, self.isa)
            instruction_str = encoded.instruction_str
            if self.reorder_buffer.full(instruction):
                log.debug('decode.stalled',
                          reason='backend_full',
                          instruction=instruction_str)
                return
            if self.reorder_buffer.feed(instruction) is False:
                log.debug('decode.stalled',
                          reason='register_read_ports',
                          instruction=instruction_str)
                return
            n_issue += 1
            # Dispatch is in order, so the head of the future queue is the
            # instruction just dispatched.
            del self.future_queue[0]
            log.debug('decode.dispatch', instruction=instruction_str, issued=n_issue)

    def trigger(self):
        for pending in self.future_queue:
            pending.remaining = max(0, pending.remaining - 1)
        self.current_queue = self.future_queue
        self.future_queue = copy(self.current_queue)

    def _clear(self):
        log.debug('decode.flush', buffered=len(self.future_queue))
        self.current_queue = []
        self.future_queue = []

    def flush(self):
        self._clear()
        self.reorder_buffer.flush()

    def replay(self):
        """Discard fetched instructions without flushing retained ROB entries."""
        self._clear()


def _decode(fetched, isa=None):
    if fetched.instruction is not None:
        return fetched.instruction
    decoded = decode_instruction(fetched.instruction_word, fetched.pc, isa)
    if decoded.op in CONDITIONAL_BRANCHES:
        decoded.branch_info = fetched.branch_info
    return decoded
