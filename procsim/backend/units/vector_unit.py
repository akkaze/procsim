from procsim.backend.units.integer_unit import IntegerUnit
from procsim.backend.instructions.vector.integer import VectorInteger


class VectorUnit(IntegerUnit):
    """A single execution unit for integer vector operations."""

    def capability(self):
        return VectorInteger
