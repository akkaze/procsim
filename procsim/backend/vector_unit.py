from procsim.backend.integer_unit import IntegerUnit
from procsim.backend.instructions.vector.vector import Vector


class VectorUnit(IntegerUnit):
    """A single execution unit for integer vector operations."""

    def capability(self):
        return Vector
