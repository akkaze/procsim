class MSHR:
    """Track one outstanding cache-line fill and its merged CPU accesses."""

    def __init__(self, line_address, critical_address, victim_way, victim):
        self.line_address = line_address
        self.critical_address = critical_address
        self.victim_way = victim_way
        self.victim = victim
        self.waiters = []
        self.line_request = None
        self.stage = 'writeback' if victim is not None and victim.dirty else 'fill'
