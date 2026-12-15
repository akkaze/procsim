from typing import Any, Optional


class QueueEntry:
    """An entry in a ReorderBuffer's circular queue."""

    dest: Optional[str]
    value: Any
    done: bool
    kind: Optional[str]
    op: Any
    op_value: int
    spec_exec: bool
    uid: Optional[int]
    control_ready: bool
    branch_target: Any
    vector_state: Any
    csr_operand: Any
    flags: int
    pc: Optional[int]

    def __init__(self, dest: Optional[str], value: Any = None,
                 done: bool = False, kind: Optional[str] = None,
                 spec_exec: bool = False) -> None:
        self.dest = dest
        self.value = value
        self.done = done
        self.kind = kind
        self.op = None
        self.op_value = 0
        self.spec_exec = spec_exec
        self.uid = None
        self.control_ready = True
        self.branch_target = None
        self.vector_state = None
        self.csr_operand = None
        self.flags = 0
        self.pc = None

    def __repr__(self) -> str:
        return ('QueueEntry(%r, %r, %r, %r, %r)'
                % (self.dest, self.value, self.done, self.kind, self.spec_exec))
