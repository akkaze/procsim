from procsim.branch.predictor import Predictor

MASK_BITS = 2


class GShare(Predictor):
    """A gshare Predictor that XORs the program counter with global history.

    The counter table is indexed by ``(pc >> 2) ^ history``, masked to the
    table size. The history register shifts in the resolved direction of every
    conditional branch, so correlated branches index different counters.

    Args:
        n_entries: Number of saturating counters (rounded up to a power of two).
        n_prediction_bits: Number of bits per saturating counter.
        history_bits: Width of the global history register.
    """

    def __init__(self, n_entries, n_prediction_bits, history_bits):
        super().__init__()
        if n_entries < 1:
            raise ValueError('n_entries must be >= 1')
        if n_prediction_bits < 1:
            raise ValueError('n_prediction_bits must be >= 1')
        if history_bits < 1:
            raise ValueError('history_bits must be >= 1')
        self.n_entries = n_entries
        self.n_prediction_bits = n_prediction_bits
        self.history_bits = history_bits
        self.history_mask = (1 << history_bits) - 1
        self.index_mask = n_entries - 1
        self.history = 0
        self.history_table = [2**(n_prediction_bits - 1)] * n_entries

    def predict(self, instruction):
        counter = self.history_table[self._index(instruction.pc)]
        taken = counter >= 2**(self.n_prediction_bits - 1)
        return self._branch_info(instruction, taken)

    def receive(self, addr, taken):
        index = self._index(addr)
        counter = self.history_table[index]
        if taken:
            counter += 1
        else:
            counter -= 1
        counter = max(0, min(2**self.n_prediction_bits - 1, counter))
        self.history_table[index] = counter
        self.history = ((self.history << 1) | int(taken)) & self.history_mask

    def _index(self, pc):
        return ((pc >> MASK_BITS) ^ self.history) & self.index_mask
