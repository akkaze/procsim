from collections import OrderedDict

from procsim.core.clocked import Clocked

REASONS = OrderedDict([
    ('branch_mispredict', 'Branch mispredict flush'),
    ('instruction_fetch', 'Instruction fetch (L1I miss/bandwidth)'),
    ('front_end_full', 'Front end full (decode/ROB back-pressure)'),
    ('execution_latency', 'Backend execution latency (operands/precision)'),
    ('in_order_commit', 'In-order commit waiting (speculative/control head)'),
    ('memory_order_replay', 'Memory-order replay'),
    ('pipeline_drain', 'Pipeline fill/drain and other'),
    ('throughput', 'Committed at capacity (not a stall)'),
])


class BottleneckProfiler(Clocked):
    """Attribute every CPU cycle to the pipeline's dominant limiter.

    The profiler is registered last on the clock so it observes the state each
    component produced this cycle. Cycles where the reorder buffer made
    progress are counted as throughput even if fetch or memory were busy, so
    the histogram describes what limited retirement rather than utilisation.

    Args:
        processor: Processor whose components are sampled.
        enabled: If False, sampling is skipped and the report is omitted.
    """

    processor: object
    enabled: bool
    n_cycles: int
    counts: dict
    current_reason: object
    rob: object
    fetch: object
    superscalar_width: int
    _last_committed: int
    _last_fetched: int
    _last_flushes: int
    _last_violations: int

    def __init__(self, processor, enabled=True):
        super().__init__()
        self.processor = processor
        self.enabled = enabled
        self.rob = processor.reorder_buffer
        self.fetch = processor.fetch
        self.superscalar_width = processor.superscalar_width
        self.n_cycles = 0
        self.counts = OrderedDict((reason, 0) for reason in REASONS)
        self.current_reason = None
        self._last_committed = 0
        self._last_fetched = 0
        self._last_flushes = 0
        self._last_violations = 0

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    def operate(self):
        if not self.enabled:
            return
        rob = self.rob
        fetch = self.fetch
        committed = rob.n_committed - self._last_committed
        fetched = fetch.n_instructions_fetched - self._last_fetched
        flushes = rob.n_flushes - self._last_flushes
        violations = rob.n_memory_order_violations - self._last_violations
        self._last_committed = rob.n_committed
        self._last_fetched = fetch.n_instructions_fetched
        self._last_flushes = rob.n_flushes
        self._last_violations = rob.n_memory_order_violations
        self.n_cycles += 1

        block = rob.commit_block_reason
        stall = fetch.stall_reason

        if flushes:
            reason = 'branch_mispredict'
        elif committed or fetched:
            if block == 'not_done':
                reason = 'execution_latency'
            elif block in ('speculative', 'control'):
                reason = 'in_order_commit'
            elif block == 'replay':
                reason = 'memory_order_replay'
            elif committed >= self.superscalar_width:
                reason = 'throughput'
            elif stall == 'icache':
                reason = 'instruction_fetch'
            elif stall == 'decode_full':
                reason = 'front_end_full'
            else:
                reason = 'pipeline_drain'
        elif violations:
            reason = 'memory_order_replay'
        elif stall == 'icache':
            reason = 'instruction_fetch'
        elif stall == 'decode_full':
            reason = 'front_end_full'
        elif block == 'not_done':
            reason = 'execution_latency'
        elif block in ('speculative', 'control'):
            reason = 'in_order_commit'
        elif block == 'replay':
            reason = 'memory_order_replay'
        else:
            reason = 'pipeline_drain'
        self.counts[reason] += 1
        self.current_reason = reason

    def trigger(self):
        pass

    def summary(self):
        """Return (label, cycles, percentage) rows, largest first."""
        total = max(1, self.total)
        rows = [(REASONS[reason], cycles, cycles / total)
                for reason, cycles in self.counts.items() if cycles]
        rows.sort(key=lambda row: row[1], reverse=True)
        return rows
