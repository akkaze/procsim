from copy import copy
from typing import Any, Optional

from procsim.backend.instructions.memory.memory_access import MemoryAccess
from procsim.backend.instructions.memory.load import Load
from procsim.backend.instructions.memory.store import Store
from procsim.backend.instructions.vector.load import VectorLoad
from procsim.backend.instructions.vector.store import VectorStore
from procsim.backend.result import Result
from procsim.core.logging import get_logger
from procsim.core.pipeline_stage import PipelineStage
from procsim.isa.scalar import UINT32_MASK

log = get_logger('load_store_queue')

class LoadStoreQueue(PipelineStage):
    """Memory-ordering LSQ with speculative loads and selective replay.

    Args:
        memory: Memory instructions should execute on.
        broadcast_bus: BroadcastBus to publish Results to.
        capacity: Size of the queue. (Max MemoryAccess Instructions that can be
            contained within the LoadStoreQueue at any one time.)
        data_forwarding: If True, Stores forward results to later Loads.
    """

    CAPACITY: int
    width: int
    memory: Any
    broadcast_bus: Any
    spec_exec: dict[int, Any]
    current_queue: list[Any]
    future_queue: list[Any]
    data_forwarding: bool
    bypassing: bool
    completed_speculative_loads: dict[int, set[int]]
    speculative_load_execution: set[int]
    cancelled_memory: list[Any]
    violation_uid: Optional[int]
    memory_order_violation_handler: Any
    n_forwarded_loads: int
    stall_reason: Optional[str]

    def __init__(self, memory: Any, broadcast_bus: Any, capacity: int = 32,
                 width: int = 4, data_forwarding: bool = True,
                 bypassing: bool = True) -> None:
        super().__init__()
        if capacity < 1:
            raise ValueError('capacity must be >= 1')
        self.CAPACITY = capacity
        self.width = width
        self.memory = memory
        self.broadcast_bus = broadcast_bus
        self.spec_exec = {}
        self.current_queue = []
        self.future_queue = []
        self.data_forwarding = data_forwarding
        self.bypassing = bypassing
        self.completed_speculative_loads = {}
        self.speculative_load_execution = set()
        self.cancelled_memory = []
        self.violation_uid = None
        self.memory_order_violation_handler = None
        self.n_forwarded_loads = 0
        self.stall_reason = None

    def feed(self, instruction: MemoryAccess) -> None:
        """Insert a MemoryAccess Instruction into the LoadStoreQueue.

        Args:
            instruction: MemoryAccess Instruction to insert.
        """
        assert len(self.future_queue) < self.CAPACITY,\
            'LoadStoreQueue fed when full'
        assert isinstance(instruction, MemoryAccess),\
            'LoadStoreQueue fed non-MemoryAccess Instruction'
        self.future_queue.append(instruction)
        self.spec_exec[instruction.uid] = instruction.spec_exec
        log.debug('load_store_queue.feed',
                  tag=instruction.tag,
                  uid=instruction.uid,
                  kind=type(instruction).__name__.lower(),
                  speculative=instruction.spec_exec,
                  queued=len(self.future_queue))

    def speculative_execution_off(self, uid: int) -> None:
        """Turn off the speculative execution status of an Instruction.

        Args:
            uid: UID of Instruction whose status to change to not speculative.
        """
        if uid in self.spec_exec:
            self.spec_exec[uid] = False
        log.debug('load_store_queue.non_speculative', uid=uid)

    def full(self) -> bool:
        """Return True if the LoadStoreQueue is full.

        Returns:
            True if the LoadStoreQueue is unable to be fed more Instructions.
        """
        return len(self.future_queue) == self.CAPACITY

    def operate(self) -> None:
        memory = self.memory
        timed = memory.is_timed
        for entry in self.cancelled_memory[:]:
            if memory.complete(entry):
                log.debug('load_store_queue.cancelled_complete',
                          tag=entry.tag,
                          uid=entry.uid,
                          address=entry.address)
                self.cancelled_memory.remove(entry)

        n_op = 0
        next_idx = 0
        unk_addr = set()
        self.stall_reason = None

        while len(self.current_queue) > next_idx and n_op < self.width:
            n_op += 1

            entry = self.current_queue[next_idx]
            address = entry.address
            speculative = self.spec_exec[entry.uid]
            if ((speculative and entry.is_write)
                    or not entry.can_dispatch()):
                reason = ('speculative_store'
                          if speculative and entry.is_write else 'operands')
                self.stall_reason = reason
                log.debug('load_store_queue.wait',
                          tag=entry.tag,
                          uid=entry.uid,
                          reason=reason,
                          address=address)
                if entry.is_write and not speculative:
                    # A non-speculative store with an unresolved address blocks
                    # all younger accesses. A known address only blocks
                    # non-speculative overlaps; speculative loads may proceed
                    # and are validated when this store becomes ready.
                    if address is None:
                        return
                    unk_addr.update(self._access_addresses(entry))
                next_idx += 1
                continue

            if (not speculative and not entry.memory_pending
                    and self._overlaps_unknown(entry, unk_addr)):
                next_idx += 1
                continue

            if entry.is_write:
                violation_uid = self._find_memory_order_violation(entry)
                if violation_uid is not None:
                    self.violation_uid = violation_uid
                    log.debug('load_store_queue.memory_order_violation',
                              store_tag=entry.tag,
                              store_uid=entry.uid,
                              load_uid=violation_uid,
                              address=entry.address)
                    if self.memory_order_violation_handler is not None:
                        self.memory_order_violation_handler(violation_uid)
                    return

            entry.DELAY = max(0, entry.DELAY - 1)
            if entry.DELAY > 0 and not entry.forwarded:
                next_idx += 1
                continue

            if (not entry.is_write and not entry.forwarded
                    and self.data_forwarding and isinstance(entry, Load)):
                forwarded = self._forward_value(next_idx, entry)
                if forwarded is not None:
                    self.n_forwarded_loads += 1
                    log.debug('load_store_queue.forward_from_store',
                              tag=entry.tag,
                              uid=entry.uid,
                              address=entry.address,
                              value=forwarded)
                    self.broadcast_bus.publish(Result(entry.tag, forwarded))
                    del self.spec_exec[entry.uid]
                    del self.current_queue[next_idx]
                    del self.future_queue[next_idx]
                    continue

            if not entry.is_write and speculative:
                self.speculative_load_execution.add(entry.uid)

            if timed and not entry.forwarded:
                if not entry.memory_pending:
                    if not memory.request(entry):
                        log.debug('load_store_queue.memory_blocked',
                                  tag=entry.tag,
                                  uid=entry.uid,
                                  address=entry.address)
                        if entry.is_write:
                            unk_addr.update(self._access_addresses(entry))
                        next_idx += 1
                        continue
                    entry.memory_pending = True
                    log.debug('load_store_queue.memory_request',
                              tag=entry.tag,
                              uid=entry.uid,
                              address=entry.address,
                              write=entry.is_write)
                if not memory.complete(entry):
                    if entry.is_write:
                        unk_addr.update(self._access_addresses(entry))
                    next_idx += 1
                    continue
                log.debug('load_store_queue.memory_complete',
                          tag=entry.tag,
                          uid=entry.uid,
                          address=entry.address)

            track_load = (not entry.is_write
                          and entry.uid in self.speculative_load_execution)
            load_addresses: Optional[set[int]] = (
                self._access_addresses(entry) if track_load else None)
            result = entry.execute(memory)  # type: ignore[call-arg]
            if timed and isinstance(entry, Store):
                result = Result(entry.tag, entry.value)
            log.debug('load_store_queue.execute',
                      tag=entry.tag,
                      uid=entry.uid,
                      kind=type(entry).__name__.lower(),
                      address=address,
                      value=entry.value if isinstance(entry, Store) else result.value,
                      forwarded=entry.forwarded)
            if result:
                self.broadcast_bus.publish(result)
            if track_load and load_addresses is not None:
                self.completed_speculative_loads[entry.uid] = load_addresses
            self.speculative_load_execution.discard(entry.uid)
            del self.spec_exec[entry.uid]
            del self.current_queue[next_idx]
            del self.future_queue[next_idx]
            if self.data_forwarding:
                self._data_forward(entry)

            # Bypassing disabled and entry was a store.
            if not self.bypassing and isinstance(entry, Store):
                return

    def _access_addresses(self, entry: Any) -> set[int]:
        """Return every byte address touched by a scalar or vector access."""
        address = entry.address
        assert address is not None
        if isinstance(entry, (VectorLoad, VectorStore)):
            return {(address + 4 * index + byte_offset) & 0xffffffff
                    for index in range(entry.vl)
                    for byte_offset in range(4)}
        return {(address + byte_offset) & 0xffffffff
                for byte_offset in range(entry.size)}

    def _overlaps_unknown(self, entry: Any, unknown: set[int]) -> bool:
        if not unknown:
            return False
        return bool(self._access_addresses(entry) & unknown)

    def _forward_value(self, index: int, load: Load) -> Optional[int]:
        """Return the load value from older Stores, or None if not covered.

        Stores that have not executed yet still hold their source operand, so
        a younger Load can read the value without waiting for the Store to
        commit or touch memory. Only complete byte coverage is forwarded;
        partial coverage falls back to the normal load path.
        """
        value = 0
        load_address = load.address
        assert load_address is not None
        for offset in range(load.size):
            address = (load_address + offset) & UINT32_MASK
            store = self._covering_store(index, address)
            if store is None:
                return None
            store_address = store.address
            assert store_address is not None
            shift = 8 * ((address - store_address) & UINT32_MASK)
            value |= ((store.value >> shift) & 0xff) << (8 * offset)
        if load.signed and load.size < 4:
            sign = 1 << (8 * load.size - 1)
            value = (value ^ sign) - sign
        return value & UINT32_MASK

    def _covering_store(self, index: int, address: int) -> Any:
        """Return the youngest older Store whose bytes include address."""
        for i in range(index - 1, -1, -1):
            entry = self.current_queue[i]
            if (isinstance(entry, Store) and entry.address is not None
                    and entry.address <= address
                    < entry.address + entry.size):
                # The youngest covering Store wins even when its value is
                # still unresolved; forwarding an older value would be wrong.
                return entry if isinstance(entry.value, int) else None
        return None

    def _find_memory_order_violation(self,
                                     store: MemoryAccess) -> Optional[int]:
        store_addresses = self._access_addresses(store)
        violations = [uid for uid, load_addresses
                      in self.completed_speculative_loads.items()
                      if uid > store.uid and store_addresses & load_addresses]
        return min(violations) if violations else None

    def _data_forward(self, ins: MemoryAccess) -> None:
        """Forward a scalar Store value to scalar Load instructions."""
        if type(ins) is not Store:
            return
        for queue_ins in self.current_queue:
            if queue_ins.address == ins.address:
                if isinstance(queue_ins, Store):
                    break
                queue_ins.forwarded = True
                log.debug('load_store_queue.forward',
                          store_tag=ins.tag,
                          load_tag=queue_ins.tag,
                          address=ins.address,
                          value=ins.value)

    def trigger(self) -> None:
        """Free up queue space by removing the executed Instructions."""
        self.current_queue = self.future_queue
        self.future_queue = copy(self.current_queue)

    def receive(self, result: Result) -> None:
        for instruction in self.current_queue:
            instruction.receive(result)

    def commit(self, uid: int) -> None:
        """Discard replay metadata after the corresponding load commits."""
        self.completed_speculative_loads.pop(uid, None)
        self.speculative_load_execution.discard(uid)

    def flush(self, uids: Any = None) -> None:  # type: ignore[override]
        """Flush speculative entries, or exactly the supplied replay UIDs."""
        log.debug('load_store_queue.flush',
                  queued=len(self.future_queue),
                  replay=uids is not None)
        if uids is None:
            retain = lambda ins: not self.spec_exec[ins.uid]
            self.completed_speculative_loads.clear()
            self.speculative_load_execution.clear()
        else:
            discarded = set(uids)
            retain = lambda ins: ins.uid not in discarded
            self.completed_speculative_loads = {
                uid: addresses
                for uid, addresses in self.completed_speculative_loads.items()
                if uid not in discarded
            }
            self.speculative_load_execution.difference_update(discarded)
        cancelled = [ins for ins in self.future_queue
                     if not retain(ins) and ins.memory_pending]
        self.cancelled_memory.extend(cancelled)
        self.current_queue = [ins for ins in self.current_queue if retain(ins)]
        self.future_queue = [ins for ins in self.future_queue if retain(ins)]
        self.spec_exec = {ins.uid: self.spec_exec[ins.uid]
                          for ins in self.future_queue}
        self.violation_uid = None
