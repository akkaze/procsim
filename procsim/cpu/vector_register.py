from procsim.isa.vector import VLMAX, VectorValue


class VectorRegister:
    """One architectural vector register containing VLMAX 32-bit lanes."""

    def __init__(self, value=None, vlmax=VLMAX):
        self.vlmax = vlmax
        self.value = self._normalize(VectorValue((0,) * vlmax)
                                     if value is None else value)

    def _normalize(self, value):
        if isinstance(value, VectorRegister):
            value = value.value
        if not isinstance(value, VectorValue):
            value = VectorValue(value)
        if len(value) != self.vlmax:
            raise ValueError('a VectorRegister must contain exactly %d lanes'
                             % self.vlmax)
        return value

    def write(self, value):
        self.value = self._normalize(value)

    def read(self):
        return self.value

    def __eq__(self, other):
        if isinstance(other, VectorRegister):
            return self.value == other.value
        if isinstance(other, (tuple, list)):
            other = VectorValue(other)
        return self.value == other

    def __repr__(self):
        return 'VectorRegister(%r)' % (self.value,)
