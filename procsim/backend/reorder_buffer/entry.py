class QueueEntry:
    """An entry in a ReorderBuffer's circular queue."""

    def __init__(self, dest, value=None, done=False, kind=None, spec_exec=False):
        self.dest = dest
        self.value = value
        self.done = done
        self.kind = kind
        self.op = None
        self.spec_exec = spec_exec
        self.uid = None
        self.control_ready = True
        self.branch_target = None
        self.vector_state = None
        self.csr_operand = None
        self.flags = 0
        self.pc = None

    def __repr__(self):
        return ('QueueEntry(%r, %r, %r, %r, %r)'
                % (self.dest, self.value, self.done, self.kind, self.spec_exec))
