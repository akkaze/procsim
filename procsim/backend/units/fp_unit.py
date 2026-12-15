from procsim.backend.units.integer_unit import IntegerUnit
from procsim.backend.instructions.scalar.floating import Floating


class FpUnit(IntegerUnit):
    """A single execution unit for RV32F floating-point instructions."""

    def capability(self):
        return Floating
