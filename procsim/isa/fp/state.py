"""Architectural floating-point state and the records operations return."""

from dataclasses import dataclass
from enum import IntFlag

FFLAGS_MASK = 0x1f
FRM_SHIFT = 5
FRM_MASK = 0x7
FCSR_MASK = 0xfff


class Fflag(IntFlag):
    """Accumulated IEEE 754 exception flags in RISC-V fflags bit order."""

    NX = 0x01
    UF = 0x02
    OF = 0x04
    DZ = 0x08
    NV = 0x10


@dataclass(frozen=True)
class FpResult:
    """A 32-bit result bit pattern plus the exception flags it raised.

    ``value`` is either an IEEE 754 bit pattern or a small integer for the
    compare/classify/conversion instructions.
    """

    value: int
    flags: Fflag


class FloatState:
    """Architectural fcsr: exception flags plus the rounding-mode field."""

    def __init__(self, fcsr=0):
        self.fcsr = fcsr & FCSR_MASK

    @property
    def fflags(self) -> int:
        return self.fcsr & FFLAGS_MASK

    @fflags.setter
    def fflags(self, flags: int) -> None:
        self.fcsr = (self.fcsr & ~FFLAGS_MASK) | (flags & FFLAGS_MASK)

    @property
    def frm(self) -> int:
        return (self.fcsr >> FRM_SHIFT) & FRM_MASK

    @frm.setter
    def frm(self, frm: int) -> None:
        self.fcsr = ((self.fcsr & ~(FRM_MASK << FRM_SHIFT))
                     | ((frm & FRM_MASK) << FRM_SHIFT))

    def write_fcsr(self, fcsr):
        self.fcsr = fcsr & FCSR_MASK

    def reset(self):
        self.fcsr = 0
