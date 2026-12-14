from copy import copy
from typing import Any, Optional

from procsim.backend.instructions.memory.load import Load
from procsim.backend.instructions.memory.store import Store
from procsim.backend.instructions.scalar.conditional import Conditional
from procsim.backend.instructions.scalar.floating import Floating
from procsim.backend.instructions.scalar.integer_logical import IntegerLogical
from procsim.backend.instructions.scalar.jump_register import JumpRegister
from procsim.backend.instructions.vector.integer import VectorInteger
from procsim.backend.instructions.vector.load import VectorLoad
from procsim.backend.instructions.vector.store import VectorStore
from procsim.backend.reorder_buffer.entry import QueueEntry
from procsim.backend.result import Result
from procsim.backend.subscriber import Subscriber
from procsim.core.end_of_program import EndOfProgram
from procsim.isa.fp import FFLAGS_MASK, FloatState
from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import (
    CONDITIONAL_BRANCHES,
    FP_CSR,
    FP_INSTRUCTIONS,
    FP_LOADS,
    FP_STORES,
    HALTS,
    JUMPS,
    LOADS,
    STORES,
    VECTOR_ALU,
    VECTOR_CONFIG,
    VECTOR_LOADS,
    VECTOR_STORES,
    VECTOR_VI_ALU,
    VECTOR_VV_ALU,
    VECTOR_VX_ALU,
    Opcode,
)
from procsim.isa.scalar import (
    LOAD_SIZES,
    SIGNED_LOADS,
    STORE_SIZES,
    UINT32_MASK,
)
from procsim.isa.vector import VLMAX, VectorConfig, VectorState
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage

log = get_logger('reorder_buffer')

# Every instruction is classified once, at import time, so the per-instruction
# dispatch and the per-cycle commit loop compare small ints instead of hashing
# the Opcode Enum (``op in frozenset`` hashes the member name each time).
QUEUE_REGISTER = 0
QUEUE_MEMORY = 1
QUEUE_CONTROL = 2

_KIND_INTEGER = 0
_KIND_HALT = 1
_KIND_FENCE = 2
_KIND_BRANCH = 3
_KIND_JUMP = 4
_KIND_LOAD = 5
_KIND_STORE = 6
_KIND_FP_LOAD = 7
_KIND_FP_STORE = 8
_KIND_FP_CSR = 9
_KIND_FP = 10
_KIND_VECTOR_CONFIG = 11
_KIND_VECTOR_ALU = 12
_KIND_VECTOR_LOAD = 13
_KIND_VECTOR_STORE = 14


def _dispatch_kind(op: Opcode) -> int:
    """Return how ``feed`` must dispatch one opcode."""
    if op in HALTS:
        return _KIND_HALT
    if op == Opcode.FENCE:
        return _KIND_FENCE
    if op in CONDITIONAL_BRANCHES:
        return _KIND_BRANCH
    if op in JUMPS:
        return _KIND_JUMP
    if op in LOADS:
        return _KIND_LOAD
    if op in STORES:
        return _KIND_STORE
    if op in FP_LOADS:
        return _KIND_FP_LOAD
    if op in FP_STORES:
        return _KIND_FP_STORE
    if op in FP_CSR:
        return _KIND_FP_CSR
    if op in FP_INSTRUCTIONS:
        return _KIND_FP
    if op in VECTOR_CONFIG:
        return _KIND_VECTOR_CONFIG
    if op in VECTOR_ALU:
        return _KIND_VECTOR_ALU
    if op in VECTOR_LOADS:
        return _KIND_VECTOR_LOAD
    if op in VECTOR_STORES:
        return _KIND_VECTOR_STORE
    return _KIND_INTEGER


def _queue_type(op: Opcode) -> int:
    """Return the execution queue an opcode is dispatched to."""
    if (op in LOADS or op in STORES or op in FP_LOADS or op in FP_STORES
            or op in VECTOR_LOADS or op in VECTOR_STORES):
        return QUEUE_MEMORY
    if op in FP_CSR:
        return QUEUE_CONTROL
    if (op in HALTS or op == Opcode.JAL or op == Opcode.FENCE
            or op in VECTOR_CONFIG):
        return QUEUE_CONTROL
    return QUEUE_REGISTER


_DISPATCH_KIND = {op.value: _dispatch_kind(op) for op in Opcode}
_QUEUE_TYPE = {op.value: _queue_type(op) for op in Opcode}


class ReorderBuffer(PipelineStage, Subscriber):
    """A ReorderBuffer that facilitates out-of-order instruction execution."""

    REGISTER = QUEUE_REGISTER
    MEMORY = QUEUE_MEMORY
    CONTROL = QUEUE_CONTROL

    timing: Any
    register_file: Any
    vector_register_file: Any
    fp_register_file: Any
    broadcast_bus: Any
    reservation_station: Any
    load_store_queue: Any
    branch_predictor: Any
    flush_root: Any
    width: int
    n_issued: int
    n_committed: int
    n_branch_correct: int
    n_branch_incorrect: int
    n_flushes: int
    n_memory_order_violations: int
    commit_block_reason: Optional[str]
    memory_order_violation_uid: Optional[int]
    CAPACITY: int
    ID_PREFIX: str
    current_head_id: Optional[int]
    current_tail_id: Optional[int]
    future_head_id: Optional[int]
    future_tail_id: Optional[int]
    current_queue: dict[str, QueueEntry]
    future_queue: dict[str, QueueEntry]
    register_alias_table: dict[str, str]
    spec_exec: bool
    memory_uid: int
    vector_state: VectorState
    committed_vector_state: VectorConfig
    fp_state: FloatState

    def __init__(self, reg_file: Any, res_station: Any, load_store_queue: Any,
                 branch_predictor: Any = None, capacity: int = 32,
                 width: int = 4, vector_register_file: Any = None,
                 fp_register_file: Any = None, broadcast_bus: Any = None,
                 timing: Any = None, vlen: int = 128,
                 elen: int = 32) -> None:
        super().__init__()
        if timing is None:
            raise ValueError('timing 必须由 PipelineTiming.from_config() '
                             '传入，不能为 None')
        self.timing = timing
        self.register_file = reg_file
        self.vector_register_file = (reg_file if vector_register_file is None
                                     else vector_register_file)
        self.fp_register_file = (reg_file if fp_register_file is None
                                 else fp_register_file)
        self.broadcast_bus = broadcast_bus
        self.reservation_station = res_station
        self.load_store_queue = load_store_queue
        self.branch_predictor = branch_predictor
        self.flush_root = None
        self.width = width
        self.n_issued = 0
        self.n_committed = 0
        self.n_branch_correct = 0
        self.n_branch_incorrect = 0
        self.n_flushes = 0
        self.n_memory_order_violations = 0
        self.commit_block_reason = None
        self.memory_order_violation_uid = None
        self.load_store_queue.memory_order_violation_handler = (
            self._record_memory_order_violation)

        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        self.CAPACITY = capacity
        self.ID_PREFIX = 'ROB'
        self.current_head_id = None
        self.current_tail_id = 0
        self.future_head_id = None
        self.future_tail_id = 0
        self.current_queue = {}
        self.future_queue = {}

        self.register_alias_table = {}
        self.spec_exec = False
        self.memory_uid = 0
        self.vector_state = VectorState(vlen=vlen, elen=elen)
        self.committed_vector_state = self.vector_state.snapshot()
        self.fp_state = FloatState()

    def feed(self, front_end_ins: RiscvInstruction) -> bool:
        """Insert an RV32IM/RV32F/RVV instruction into the ReorderBuffer."""
        assert not self.full(front_end_ins), 'ReorderBuffer fed when full'
        register_values = self._read_register_values(front_end_ins)
        if register_values is None:
            return False
        self.n_issued += 1

        op = front_end_ins.op
        kind = _DISPATCH_KIND[op.value]
        queue_id = self._get_queue_id()
        back_end_ins: Any = None

        if kind == _KIND_HALT:
            queue_entry = QueueEntry(dest=None, done=True, kind='halt',
                                     spec_exec=self.spec_exec)
        elif kind == _KIND_FENCE:
            queue_entry = QueueEntry(dest=None, done=True, kind='fence',
                                     spec_exec=self.spec_exec)
        elif kind == _KIND_BRANCH:
            back_end_ins = Conditional(
                queue_id,
                op,
                self._translate_operand(front_end_ins.rs1, register_values),
                self._translate_operand(front_end_ins.rs2, register_values))
            queue_entry = QueueEntry(dest='pc',
                                     value=front_end_ins.branch_info,
                                     done=True,
                                     kind='branch',
                                     spec_exec=self.spec_exec)
            queue_entry.control_ready = False
            self.spec_exec = True
        elif kind == _KIND_JUMP:
            if op == Opcode.JALR:
                back_end_ins = JumpRegister(
                    queue_id,
                    self._translate_operand(front_end_ins.rs1, register_values),
                    front_end_ins.imm)
            queue_entry = self._link_entry(
                front_end_ins, queue_id, 'jump', done=True)
            if op == Opcode.JALR:
                queue_entry.control_ready = False
        elif kind == _KIND_LOAD:
            uid = self._next_memory_uid()
            back_end_ins = Load(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                size=LOAD_SIZES[op],
                signed=op in SIGNED_LOADS)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'load',
                                           done=False)
            queue_entry.uid = uid
        elif kind == _KIND_STORE:
            uid = self._next_memory_uid()
            back_end_ins = Store(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                self._translate_operand(front_end_ins.rs2, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                size=STORE_SIZES[op])
            queue_entry = QueueEntry(dest=None,
                                     done=not self.load_store_queue.memory.is_timed,
                                     kind='store',
                                     spec_exec=self.spec_exec)
            queue_entry.uid = uid
        elif kind == _KIND_FP_LOAD:
            uid = self._next_memory_uid()
            back_end_ins = Load(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                size=4,
                signed=False)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'load',
                                           done=False)
            queue_entry.uid = uid
        elif kind == _KIND_FP_STORE:
            uid = self._next_memory_uid()
            back_end_ins = Store(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                self._translate_operand(front_end_ins.rs2, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                size=4)
            queue_entry = QueueEntry(dest=None,
                                     done=not self.load_store_queue.memory.is_timed,
                                     kind='store',
                                     spec_exec=self.spec_exec)
            queue_entry.uid = uid
        elif kind == _KIND_FP_CSR:
            if front_end_ins.rs1 is None:
                operand = front_end_ins.imm
            else:
                operand = self._translate_operand(front_end_ins.rs1,
                                                  register_values)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'fp_csr',
                                           done=isinstance(operand, int))
            queue_entry.csr_operand = operand
        elif kind == _KIND_FP:
            operand_1 = self._translate_operand(front_end_ins.rs1,
                                                register_values)
            operand_2 = (None if front_end_ins.rs2 is None
                         else self._translate_operand(front_end_ins.rs2,
                                                      register_values))
            operand_3 = (None if front_end_ins.rs3 is None
                         else self._translate_operand(front_end_ins.rs3,
                                                      register_values))
            back_end_ins = Floating(queue_id, op, operand_1, operand_2,
                                    operand_3)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'alu')
        elif kind == _KIND_VECTOR_CONFIG:
            vtype = (self._vector_vtype(front_end_ins, register_values))
            avl = self._vector_avl(front_end_ins, register_values)
            vl = self.vector_state.configure(vtype, avl)
            front_end_ins.vtype = vtype
            front_end_ins.vl = vl
            dest = front_end_ins.rd
            if dest == 'x0':
                dest = None
            if dest is not None:
                self.register_alias_table[dest] = queue_id
            queue_entry = QueueEntry(dest=dest, value=vl, done=True,
                                     kind='vector_config',
                                     spec_exec=self.spec_exec)
            queue_entry.vector_state = VectorConfig(vl, vtype)
        elif kind == _KIND_VECTOR_ALU:
            front_end_ins.vl = self.vector_state.vl
            vector_operand = (self._translate_operand(front_end_ins.rs2,
                                                      register_values)
                              if front_end_ins.rs2 is not None else None)
            if op in VECTOR_VV_ALU or op in VECTOR_VX_ALU:
                operand = self._translate_operand(front_end_ins.rs1,
                                                  register_values)
            elif op in VECTOR_VI_ALU or op == Opcode.VMV_V_I:
                operand = front_end_ins.imm
            else:
                operand = self._translate_operand(front_end_ins.rs1,
                                                  register_values)
            back_end_ins = VectorInteger(queue_id, op, vector_operand, operand,
                                         front_end_ins.vl,
                                         vlmax=self.vector_state.vlmax)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'alu')
        elif kind == _KIND_VECTOR_LOAD:
            uid = self._next_memory_uid()
            front_end_ins.vl = self.vector_state.vl
            back_end_ins = VectorLoad(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                vl=front_end_ins.vl)
            queue_entry = self._link_entry(front_end_ins, queue_id,
                                           'vector_load', done=False)
            queue_entry.uid = uid
        elif kind == _KIND_VECTOR_STORE:
            uid = self._next_memory_uid()
            front_end_ins.vl = self.vector_state.vl
            back_end_ins = VectorStore(
                queue_id,
                self._translate_operand(front_end_ins.rs1, register_values),
                self._translate_operand(front_end_ins.rs2, register_values),
                uid,
                self.spec_exec,
                imm=front_end_ins.imm,
                vl=front_end_ins.vl)
            queue_entry = QueueEntry(dest=None,
                                     done=not self.load_store_queue.memory.is_timed,
                                     kind='vector_store',
                                     spec_exec=self.spec_exec)
            queue_entry.uid = uid
        else:
            operand_1 = (front_end_ins.pc if op == Opcode.AUIPC
                         else self._translate_operand(front_end_ins.rs1,
                                                      register_values))
            if front_end_ins.rs2 is None:
                operand_2 = front_end_ins.imm
            else:
                operand_2 = self._translate_operand(front_end_ins.rs2,
                                                    register_values)
            back_end_ins = IntegerLogical(queue_id, op, operand_1, operand_2)
            queue_entry = self._link_entry(front_end_ins, queue_id, 'alu')

        queue_entry.pc = front_end_ins.pc
        queue_entry.op = op
        if back_end_ins is not None:
            back_end_ins.DELAY = self.timing.instruction_delay(op)
        self.future_queue[queue_id] = queue_entry

        typ = self._classify(op)
        if typ == self.REGISTER:
            self.reservation_station.feed(back_end_ins)
        elif typ == self.MEMORY:
            self.load_store_queue.feed(back_end_ins)
        log.debug('reorder_buffer.dispatch',
                  tag=queue_id,
                  instruction=op,
                  destination=queue_entry.dest,
                  speculative=queue_entry.spec_exec,
                  buffered=len(self.future_queue))
        return True

    def full(self, front_end_ins: RiscvInstruction) -> bool:  # type: ignore[override]
        """Return True if the ReorderBuffer cannot accept the instruction."""
        if self.future_tail_id is None:
            return True
        typ = self._classify(front_end_ins.op)
        if typ == self.REGISTER:
            return self.reservation_station.full()
        if typ == self.MEMORY:
            return self.load_store_queue.full()
        return False

    def operate(self) -> None:
        """Replay memory-order violations, then commit completed instructions."""
        self.commit_block_reason = None
        if self.memory_order_violation_uid is not None:
            self._process_memory_order_violation()
            self.commit_block_reason = 'replay'
            return

        n_commit = 0
        start_head_id = self.current_head_id
        while self.current_head_id is not None:
            if self.current_head_id == self.current_tail_id:
                self.current_head_id = None
                break
            if n_commit > 0 and self.current_head_id == start_head_id:
                self.current_head_id = None
                break
            if n_commit == self.width:
                break

            id = self.ID_PREFIX + str(self.current_head_id)
            head = self.current_queue[id]
            if not head.done or not head.control_ready or head.spec_exec:
                self.commit_block_reason = ('not_done' if not head.done
                                            else 'control' if not head.control_ready
                                            else 'speculative')
                log.debug('reorder_buffer.commit_blocked',
                          tag=id,
                          kind=head.kind,
                          done=head.done,
                          control_ready=head.control_ready,
                          reason='not_done' if not head.done else 'speculative')
                break

            committed = True
            if head.kind in ('store', 'vector_store'):
                self._advance_head()
                log.debug('reorder_buffer.commit', tag=id, kind=head.kind)
            elif head.kind == 'branch':
                self._process_conditional_queue_entry(head)
                log.debug('reorder_buffer.commit', tag=id, kind='branch')
            elif head.kind == 'halt':
                log.debug('reorder_buffer.commit', tag=id, kind='halt')
                raise EndOfProgram()
            elif head.op == Opcode.JALR:
                committed = self._process_jump_entry(head)
                log.debug('reorder_buffer.commit', tag=id, kind='jump')
            elif head.kind == 'vector_config':
                committed = self._process_queue_entry(head)
                if committed:
                    self.committed_vector_state = head.vector_state
                log.debug('reorder_buffer.commit', tag=id,
                          kind='vector_config')
            elif head.op in FP_CSR:
                committed = self._process_fp_csr_entry(head)
                log.debug('reorder_buffer.commit', tag=id, kind='fp_csr')
            else:
                committed = self._process_queue_entry(head)
                log.debug('reorder_buffer.commit',
                          tag=id,
                          kind=head.kind,
                          destination=head.dest,
                          value=head.value)

            if not committed:
                break
            if head.kind in ('load', 'vector_load'):
                self.load_store_queue.commit(head.uid)
            n_commit += 1
            self.n_committed += 1

        if self.current_head_id is not None:
            self.future_head_id = self.current_head_id
        elif self.future_tail_id == self.current_tail_id:
            self.future_head_id = None

    def trigger(self) -> None:
        self.current_head_id = self.future_head_id
        self.current_tail_id = self.future_tail_id
        self.current_queue = self.future_queue
        self.future_queue = copy(self.current_queue)

    def receive(self, result: Result) -> None:
        """Update the QueueEntry that matches the result tag."""
        entry = self.future_queue[result.tag]
        if entry.kind == 'branch':
            entry.value.actually_taken = result.value
            entry.control_ready = True
        elif entry.op == Opcode.JALR:
            entry.branch_target = result.value
            entry.control_ready = True
        elif entry.kind == 'fp_csr':
            if entry.csr_operand == result.tag:
                entry.csr_operand = result.value
                entry.done = True
        else:
            entry.value = result.value
            entry.flags |= result.flags
            entry.done = True
        log.debug('reorder_buffer.result', tag=result.tag, value=result.value)

    def set_pipeline_flush_root(self, root: Any) -> None:
        self.flush_root = root

    def _record_memory_order_violation(self, uid: int) -> None:
        self.memory_order_violation_uid = uid

    def _process_memory_order_violation(self) -> None:
        """Replay from the first load that observed stale memory."""
        uid = self.memory_order_violation_uid
        ordered_ids = list(self.future_queue)
        replay_index = next(index for index, tag in enumerate(ordered_ids)
                            if self.future_queue[tag].uid == uid)
        replay_id = ordered_ids[replay_index]
        replay_pc = self.future_queue[replay_id].pc
        discarded_ids = ordered_ids[replay_index:]
        discarded_uids = {self.future_queue[tag].uid
                          for tag in discarded_ids
                          if self.future_queue[tag].uid is not None}

        self.flush_root.replay()
        self.reservation_station.flush(discarded_ids)
        self.load_store_queue.flush(discarded_uids)
        for tag in discarded_ids:
            self.current_queue.pop(tag, None)
            del self.future_queue[tag]

        if self.future_queue:
            tail = int(replay_id[len(self.ID_PREFIX):])
            self.current_tail_id = tail
            self.future_tail_id = tail
            self.current_head_id = (
                int(next(iter(self.current_queue))[len(self.ID_PREFIX):])
                if self.current_queue else None)
            self.future_head_id = int(
                next(iter(self.future_queue))[len(self.ID_PREFIX):])
        else:
            self.current_head_id = None
            self.current_tail_id = 0
            self.future_head_id = None
            self.future_tail_id = 0

        self.register_alias_table = {}
        self.spec_exec = False
        vector_state = self.committed_vector_state
        for tag, entry in self.future_queue.items():
            if entry.dest is not None and entry.dest != 'pc':
                self.register_alias_table[entry.dest] = tag
            self.spec_exec = entry.spec_exec
            if entry.kind == 'branch':
                self.spec_exec = True
            elif entry.kind == 'vector_config':
                vector_state = entry.vector_state
        self.vector_state.restore(vector_state)

        self.memory_order_violation_uid = None
        self.n_memory_order_violations += 1
        self.register_file['pc'] = replay_pc
        log.debug('reorder_buffer.memory_order_replay',
                  uid=uid,
                  pc=replay_pc,
                  discarded=discarded_ids)

    def flush(self) -> None:
        log.debug('reorder_buffer.flush', buffered=len(self.future_queue))
        self.current_head_id = None
        self.current_tail_id = 0
        self.future_head_id = None
        self.future_tail_id = 0
        self.current_queue = {}
        self.future_queue = {}
        self.register_alias_table = {}
        self.spec_exec = False
        self.memory_order_violation_uid = None
        self.vector_state.restore(self.committed_vector_state)
        self.reservation_station.flush()
        self.load_store_queue.flush()

    def _link_entry(self, front_end_ins: RiscvInstruction, queue_id: str,
                    kind: str, done: bool = False) -> QueueEntry:
        """Return an entry that writes rd and links it in the RAT."""
        rd = front_end_ins.rd
        if rd is None or rd == 'x0':
            return QueueEntry(dest=None, done=done, kind=kind,
                              spec_exec=self.spec_exec)
        self.register_alias_table[rd] = queue_id
        value = None
        if front_end_ins.op in (Opcode.JAL, Opcode.JALR):
            # The link value of JAL/JALR is known without execution.
            value = (front_end_ins.pc + 4) & UINT32_MASK
        return QueueEntry(dest=rd, value=value, done=done, kind=kind,
                          spec_exec=self.spec_exec)

    def _next_memory_uid(self) -> int:
        uid = self.memory_uid
        self.memory_uid += 1
        return uid

    def _classify(self, op: Opcode) -> int:
        return _QUEUE_TYPE[op.value]

    def _vector_avl(self, front_end_ins: RiscvInstruction,
                    register_values: dict[str, Any]) -> int:
        if front_end_ins.op == Opcode.VSETIVLI:
            return front_end_ins.imm
        if front_end_ins.rs1 is None or front_end_ins.rs1 == 'x0':
            return VLMAX
        return register_values[front_end_ins.rs1]

    def _vector_vtype(self, front_end_ins: RiscvInstruction,
                      register_values: dict[str, Any]) -> int:
        if front_end_ins.op == Opcode.VSETVL:
            if front_end_ins.rs2 is None or front_end_ins.rs2 == 'x0':
                return 0
            return register_values[front_end_ins.rs2]
        return front_end_ins.vtype

    def _get_queue_id(self) -> str:
        assert self.future_tail_id is not None, 'No free slot in ROB'
        id = self.ID_PREFIX + str(self.future_tail_id)
        if self.future_head_id is None:
            self.future_head_id = self.future_tail_id
        self.future_tail_id = (self.future_tail_id + 1) % self.CAPACITY
        if self.future_tail_id == self.future_head_id:
            self.future_tail_id = None
        return id

    def _read_register_values(
            self, front_end_ins: RiscvInstruction
    ) -> Optional[dict[str, Any]]:
        """Read non-forwarded operands from the independent register files."""
        names = [name for name in self._source_registers(front_end_ins)
                 if name not in self.register_alias_table]
        if (self.vector_register_file is self.register_file
                and self.fp_register_file is self.register_file):
            return self.register_file.request_read(names)
        scalar_names = [name for name in names
                        if not name.startswith(('v', 'f'))]
        vector_names = [name for name in names if name.startswith('v')]
        fp_names = [name for name in names if name.startswith('f')]
        values = self.register_file.request_read(scalar_names)
        if values is None:
            return None
        vector_values = self.vector_register_file.request_read(vector_names)
        if vector_values is None:
            return None
        fp_values = self.fp_register_file.request_read(fp_names)
        if fp_values is None:
            return None
        values.update(vector_values)
        values.update(fp_values)
        return values

    def _source_registers(self,
                          front_end_ins: RiscvInstruction) -> tuple[str, ...]:
        names = []
        for register in (front_end_ins.rs1, front_end_ins.rs2,
                         front_end_ins.rs3):
            if register is not None:
                names.append(register)
        return tuple(name for name in names if name != 'x0')

    def _translate_operand(self, register_name: Optional[str],
                           register_values: dict[str, Any]) -> Any:
        if register_name is None or register_name == 'x0':
            return 0
        if register_name in self.register_alias_table:
            rob_id = self.register_alias_table[register_name]
            entry = self.future_queue[rob_id]
            if entry.kind == 'fp_csr':
                # The CSR value only exists once the instruction commits and
                # broadcasts its result.
                return rob_id
            if entry.done:
                return entry.value
            return rob_id
        return register_values[register_name]

    def _advance_head(self) -> None:
        head_id = self.current_head_id
        assert head_id is not None
        id = self.ID_PREFIX + str(head_id)
        del self.current_queue[id]
        del self.future_queue[id]
        if self.future_tail_id is None:
            self.future_tail_id = head_id
        self.current_head_id = (head_id + 1) % self.CAPACITY
        if self.current_head_id == self.current_tail_id:
            self.current_head_id = None

    def _register_file_for(self, register_name: str) -> Any:
        if register_name.startswith('v'):
            return self.vector_register_file
        if register_name.startswith('f'):
            return self.fp_register_file
        return self.register_file

    def _process_queue_entry(self, entry: QueueEntry) -> bool:
        if entry.dest is not None:
            register_file = self._register_file_for(entry.dest)
            if not register_file.request_write(entry.dest, entry.value):
                return False
            id = self.ID_PREFIX + str(self.current_head_id)
            if self.register_alias_table.get(entry.dest) == id:
                del self.register_alias_table[entry.dest]
        if entry.flags:
            self.fp_state.fflags = (self.fp_state.fflags | entry.flags)
            entry.flags = 0
        self._advance_head()
        return True

    def _process_fp_csr_entry(self, entry: QueueEntry) -> bool:
        """Execute an fcsr access in program order, at commit."""
        id = self.ID_PREFIX + str(self.current_head_id)
        old_fcsr = self.fp_state.fcsr
        entry.value = self._apply_fp_csr(entry.op, entry.csr_operand or 0,
                                         old_fcsr)
        if self.broadcast_bus is not None:
            self.broadcast_bus.publish(Result(id, entry.value))
        return self._process_queue_entry(entry)

    def _apply_fp_csr(self, op: Opcode, operand: int, old_fcsr: int) -> int:
        if op == Opcode.FRCSR:
            return old_fcsr
        if op == Opcode.FRRM:
            return (old_fcsr >> 5) & 7
        if op == Opcode.FRFLAGS:
            return old_fcsr & FFLAGS_MASK
        if op == Opcode.FSCSR:
            self.fp_state.write_fcsr(operand)
            return old_fcsr
        if op == Opcode.FSRM:
            self.fp_state.frm = operand & 7
            return (old_fcsr >> 5) & 7
        if op == Opcode.FSRMI:
            self.fp_state.frm = operand & 7
            return (old_fcsr >> 5) & 7
        if op == Opcode.FSFLAGS:
            self.fp_state.fflags = operand & FFLAGS_MASK
            return old_fcsr & FFLAGS_MASK
        if op == Opcode.FSFLAGSI:
            self.fp_state.fflags = operand & FFLAGS_MASK
            return old_fcsr & FFLAGS_MASK
        raise ValueError('unsupported fcsr instruction %r' % op)

    def _process_conditional_queue_entry(self, entry: QueueEntry) -> None:
        if self.branch_predictor is not None:
            self.branch_predictor.receive(entry.value.addr,
                                          entry.value.actually_taken)
        log.debug('reorder_buffer.branch_resolved',
                  tag=self.ID_PREFIX + str(self.current_head_id),
                  pc=entry.value.addr,
                  predicted_taken=entry.value.taken,
                  actually_taken=entry.value.actually_taken,
                  correct=entry.value.taken == entry.value.actually_taken)
        if entry.value.taken == entry.value.actually_taken:
            self.n_branch_correct += 1
            head_id = self.current_head_id
            assert head_id is not None
            id = (head_id + 1) % self.CAPACITY
            self.spec_exec = False

            while id != self.current_head_id and id != self.future_tail_id:
                following = self.future_queue[self.ID_PREFIX + str(id)]
                following.spec_exec = False
                if following.kind in ('load', 'store', 'vector_load',
                                      'vector_store'):
                    self.load_store_queue.speculative_execution_off(following.uid)
                if following.kind == 'branch':
                    self.spec_exec = True
                    break
                id = (id + 1) % self.CAPACITY

            self._advance_head()
        else:
            self.flush_root.flush()
            self.n_branch_incorrect += 1
            self.n_flushes += 1
            if entry.value.taken and not entry.value.actually_taken:
                self.register_file['pc'] = entry.value.not_taken_addr
            else:
                self.register_file['pc'] = entry.value.taken_addr

    def _process_jump_entry(self, entry: QueueEntry) -> bool:
        if entry.dest is not None:
            if not self.register_file.request_write(entry.dest, entry.value):
                return False
        target = entry.branch_target
        self.flush_root.flush()
        self.register_file['pc'] = target
        log.debug('reorder_buffer.jalr_redirect', target=target)
        return True
