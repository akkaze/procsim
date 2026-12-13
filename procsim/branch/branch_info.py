class BranchInfo:
    """Information about a conditional branch instruction.

    Attributes:
        taken: True if the branch was predicted taken by the Fetch unit.
        taken_addr: Address of the next instruction if the branch is taken.
        not_taken_addr: Address of the next instruction if it is not taken.
        addr: Address of the conditional branch instruction.
        actually_taken: Resolved outcome, set by the executing branch unit.
    """

    def __init__(self, taken, taken_addr, not_taken_addr, addr):
        self.taken = taken
        self.taken_addr = taken_addr
        self.not_taken_addr = not_taken_addr
        self.addr = addr
        self.actually_taken = None

    def __repr__(self):
        return '%s(%r, %r, %r, %r)' % (type(self).__name__,
                                       self.taken,
                                       self.taken_addr,
                                       self.not_taken_addr,
                                       self.addr)

    def __eq__(self, other):
        return (isinstance(self, other.__class__)
                and self.__dict__ == other.__dict__)
