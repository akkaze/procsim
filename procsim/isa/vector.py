from dataclasses import dataclass

from procsim.isa.opcode import Opcode

VLEN = 128
ELEN = 32
VLMAX = VLEN // ELEN

VECTOR_ALU_OPERATIONS = {
    Opcode.VADD_VV: lambda left, right: left + right,
    Opcode.VADD_VX: lambda left, right: left + right,
    Opcode.VADD_VI: lambda left, right: left + right,
    Opcode.VSUB_VV: lambda left, right: left - right,
    Opcode.VSUB_VX: lambda left, right: left - right,
    Opcode.VSUB_VI: lambda left, right: left - right,
    Opcode.VMUL_VV: lambda left, right: left * right,
    Opcode.VMUL_VX: lambda left, right: left * right,
}


@dataclass(frozen=True)
class VectorConfig:
    """A committed RVV configuration: active length plus ``vtype``."""

    vl: int
    vtype: int


class VectorState:
    """Architectural RVV configuration for the implemented e32,m1 subset."""

    def __init__(self, vlen=VLEN, elen=ELEN):
        self.vlen = vlen
        self.elen = elen
        self.vlmax = vlen // elen
        self.vl = 0
        self.vtype = 0
        self.vsew = elen
        self.vlmul = 1

    def configure(self, vtype, avl):
        """Apply vtype/AVL and return the new vl."""
        vtype &= 0x7ff
        vsew = (vtype >> 3) & 0x7
        vlmul = vtype & 0x7
        if vsew != 2:
            raise ValueError('only e32 vector elements are supported')
        if vlmul != 0:
            raise ValueError('only LMUL=1 is supported')
        if avl is None or avl < 0:
            avl = self.vlmax
        self.vtype = vtype
        self.vsew = self.elen
        self.vlmul = 1
        self.vl = min(avl, self.vlmax)
        return self.vl

    def snapshot(self):
        """Return the current configuration as a value."""
        return VectorConfig(self.vl, self.vtype)

    def restore(self, config):
        self.vl = config.vl
        self.vtype = config.vtype
        self.vsew = self.elen
        self.vlmul = 1
