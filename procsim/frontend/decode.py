from copy import copy

from procsim.isa.decoder import decode_instruction
from procsim.isa.opcode import CONDITIONAL_BRANCHES
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage

log = get_logger('decode')


class Decode(PipelineStage):
    """Decode RV32IM/RV32F/RVV instruction words and dispatch them to the ROB."""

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
        self.current_timer = 0
        self.future_queue = []
        self.future_timer = 0

    def feed(self, instruction):
        assert len(self.future_queue) < self.CAPACITY, 'Decode fed when full'
        if len(self.future_queue) == 0:
            self.future_timer = max(0, self.DELAY - 1)
        self.future_queue.append(instruction)
        log.debug('decode.feed',
                  instruction=instruction.instruction_str,
                  queued=len(self.future_queue))

    def full(self):
        return len(self.future_queue) == self.CAPACITY

    def operate(self):
        if self.current_timer > 0:
            log.debug('decode.wait', remaining=self.current_timer)
            return
        n_issue = 0
        for encoded in self.current_queue:
            if n_issue == self.width:
                log.debug('decode.stalled', reason='width', issued=n_issue)
                return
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
            del self.future_queue[0]
            log.debug('decode.dispatch', instruction=instruction_str, issued=n_issue)

    def trigger(self):
        self.current_queue = self.future_queue
        self.current_timer = self.future_timer
        self.future_queue = copy(self.current_queue)
        self.future_timer = max(0, self.future_timer - 1)

    def _clear(self):
        log.debug('decode.flush', buffered=len(self.future_queue))
        self.current_queue = []
        self.current_timer = 0
        self.future_queue = []
        self.future_timer = 0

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

