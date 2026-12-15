from typing import Any, Optional

from procsim.isa.opcode import (
    CONDITIONAL_BRANCHES,
    FP_ARITHMETIC,
    FP_CLASSIFY,
    FP_COMPARES,
    FP_CSR,
    FP_DESTINATION_F,
    FP_F_FROM_X,
    FP_FUSED,
    FP_INSTRUCTIONS,
    FP_LOADS,
    FP_MIN_MAX,
    FP_SIGN_INJECTION,
    FP_SOURCE1_F,
    FP_SOURCE2_F,
    FP_STORES,
    FP_X_FROM_F,
    IMMEDIATE_ALU,
    LOADS,
    REGISTER_ALU,
    STORES,
    VECTOR_ALU,
    VECTOR_CONFIG,
    VECTOR_INSTRUCTIONS,
    VECTOR_LOADS,
    VECTOR_STORES,
    VECTOR_VI_ALU,
    VECTOR_VV_ALU,
    Opcode,
)

# Text layouts. Each opcode is mapped to exactly one of them once, at import
# time, so printing an instruction never walks the opcode sets.
_FMT_DEFAULT = 0
_FMT_LOAD = 1          # '<mn> <rd>, <imm>(<rs1>)'
_FMT_STORE = 2         # '<mn> <rs2>, <imm>(<rs1>)'
_FMT_FUSED = 3         # '<mn> <rd>, <rs1>, <rs2>, <rs3>'
_FMT_RD_RS1 = 4        # '<mn> <rd>, <rs1>'
_FMT_RD_RS1_RS2 = 5    # '<mn> <rd>, <rs1>, <rs2>'
_FMT_CSR = 6           # '<mn> <rd>[, <rs1>]'
_FMT_VSETIVLI = 7
_FMT_VSETVL = 8
_FMT_VSETVLI = 9
_FMT_RD_IMM = 10       # '<mn> <rd>, <imm>'
_FMT_VECTOR_VI = 11    # '<mn> <rd>, <rs2>, <imm>'
_FMT_VECTOR_ALU = 12   # '<mn> <rd>, <rs2>, <rs1>'
_FMT_BRANCH = 13       # '<mn> <rs1>, <rs2>, <imm>'
_FMT_UPPER_IMM = 14    # '<mn> <rd>, 0x<imm>'
_FMT_RD_RS1_IMM = 15   # '<mn> <rd>, <rs1>, <imm>'


def _text_layout(op):
    """Return the text layout id for one opcode."""
    if op in FP_LOADS or op in VECTOR_LOADS or op in LOADS:
        return _FMT_LOAD
    if op in FP_STORES or op in VECTOR_STORES or op in STORES:
        return _FMT_STORE
    if op in FP_FUSED:
        return _FMT_FUSED
    if op == Opcode.FSQRT_S or op in FP_CLASSIFY | FP_X_FROM_F | FP_F_FROM_X:
        return _FMT_RD_RS1
    if op in (FP_ARITHMETIC | FP_SIGN_INJECTION | FP_MIN_MAX | FP_COMPARES):
        return _FMT_RD_RS1_RS2
    if op in FP_CSR:
        if op in (Opcode.FSRMI, Opcode.FSFLAGSI):
            return _FMT_RD_IMM
        return _FMT_CSR
    if op in VECTOR_CONFIG:
        if op == Opcode.VSETIVLI:
            return _FMT_VSETIVLI
        if op == Opcode.VSETVL:
            return _FMT_VSETVL
        return _FMT_VSETVLI
    if op == Opcode.VMV_V_I:
        return _FMT_RD_IMM
    if op == Opcode.VMV_V_X:
        return _FMT_RD_RS1
    if op in VECTOR_VI_ALU:
        return _FMT_VECTOR_VI
    if op in VECTOR_ALU:
        return _FMT_VECTOR_ALU
    if op in CONDITIONAL_BRANCHES:
        return _FMT_BRANCH
    if op == Opcode.JALR:
        return _FMT_LOAD
    if op == Opcode.JAL:
        return _FMT_RD_IMM
    if op in (Opcode.LUI, Opcode.AUIPC):
        return _FMT_UPPER_IMM
    if op in IMMEDIATE_ALU:
        return _FMT_RD_RS1_IMM
    if op in REGISTER_ALU:
        return _FMT_RD_RS1_RS2
    return _FMT_DEFAULT


def _describe(op):
    """Return (mnemonic, register prefixes, is_vector, layout) for an opcode."""
    rd_prefix = 'v' if op in VECTOR_ALU | VECTOR_LOADS else 'x'
    rs1_prefix = 'v' if op in VECTOR_VV_ALU else 'x'
    rs2_prefix = 'v' if op in VECTOR_ALU | VECTOR_STORES else 'x'
    rs3_prefix = 'x'
    if op in FP_INSTRUCTIONS:
        rd_prefix = 'f' if op in FP_DESTINATION_F else 'x'
        rs1_prefix = 'f' if op in FP_SOURCE1_F else 'x'
        rs2_prefix = 'f' if op in FP_SOURCE2_F else 'x'
        rs3_prefix = 'f' if op in FP_FUSED else 'x'
    return (op.mnemonic, rd_prefix, rs1_prefix, rs2_prefix, rs3_prefix,
            op in VECTOR_INSTRUCTIONS, _text_layout(op))


# Keyed by Opcode.value so the per-instruction lookups below hash an int
# rather than the Enum (Enum.__hash__ hashes the member name).
_OPCODE_INFO = {op.value: _describe(op) for op in Opcode}

# Register names are built once: str() plus concatenation per operand was a
# measurable part of decoding every instruction.
_REGISTER_NAMES = {
    'x': tuple('x%d' % index for index in range(32)),
    'v': tuple('v%d' % index for index in range(32)),
    'f': tuple('f%d' % index for index in range(32)),
}


def _register_name(prefix: str, index: int) -> str:
    """Return the architectural name of one register operand."""
    names = _REGISTER_NAMES.get(prefix)
    if names is not None and 0 <= index < 32:
        return names[index]
    return prefix + str(index)


class RiscvInstruction:
    op: Opcode
    op_value: int
    pc: int
    rd: Optional[str]
    rs1: Optional[str]
    rs2: Optional[str]
    rs3: Optional[str]
    imm: int
    raw: int
    vector: bool
    vtype: Optional[int]
    vl: Optional[int]
    vm: int
    branch_info: Any
    _mnemonic: str
    _layout: int

    def __init__(self, op: Opcode, pc: int, rd: Optional[int] = None,
                 rs1: Optional[int] = None, rs2: Optional[int] = None,
                 imm: int = 0, raw: int = 0, vtype: Optional[int] = None,
                 rs3: Optional[int] = None) -> None:
        if not isinstance(op, Opcode):
            raise TypeError('op must be an Opcode')
        (mnemonic, rd_prefix, rs1_prefix, rs2_prefix, rs3_prefix, vector,
         layout) = _OPCODE_INFO[op.value]
        self.op = op
        # Cached opcode value: ``op.value`` goes through the Enum descriptor,
        # which is a Python-level call in every dispatch, execute and commit.
        self.op_value = op.value
        self.pc = pc
        self.rd = None if rd is None else _register_name(rd_prefix, rd)
        self.rs1 = None if rs1 is None else _register_name(rs1_prefix, rs1)
        self.rs2 = None if rs2 is None else _register_name(rs2_prefix, rs2)
        self.rs3 = None if rs3 is None else _register_name(rs3_prefix, rs3)
        self.imm = imm
        self.raw = raw
        self.vector = vector
        self.vtype = vtype
        self.vl = None
        self.vm = 1
        self.branch_info = None
        self._mnemonic = mnemonic
        self._layout = layout

    def __repr__(self):
        return ('RiscvInstruction(%r, pc=%r, rd=%r, rs1=%r, rs2=%r, rs3=%r, '
                'imm=%r)' % (self.op, self.pc, self.rd, self.rs1, self.rs2,
                             self.rs3, self.imm))

    def __str__(self):
        mnemonic = self._mnemonic
        layout = self._layout
        if layout == _FMT_LOAD:
            return '%s %s, %d(%s)' % (mnemonic, self.rd, self.imm, self.rs1)
        if layout == _FMT_STORE:
            return '%s %s, %d(%s)' % (mnemonic, self.rs2, self.imm, self.rs1)
        if layout == _FMT_FUSED:
            return '%s %s, %s, %s, %s' % (
                mnemonic, self.rd, self.rs1, self.rs2, self.rs3)
        if layout == _FMT_RD_RS1:
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if layout == _FMT_RD_RS1_RS2:
            return '%s %s, %s, %s' % (mnemonic, self.rd, self.rs1, self.rs2)
        if layout == _FMT_CSR:
            if self.rs1 is None:
                return '%s %s' % (mnemonic, self.rd)
            return '%s %s, %s' % (mnemonic, self.rd, self.rs1)
        if layout == _FMT_VSETIVLI:
            return '%s %s, %d, vtype=0x%x' % (
                mnemonic, self.rd, self.imm, self.vtype)
        if layout == _FMT_VSETVL:
            return '%s %s, %s, %s' % (
                mnemonic, self.rd, self.rs1, self.rs2)
        if layout == _FMT_VSETVLI:
            return '%s %s, %s, vtype=0x%x' % (
                mnemonic, self.rd, self.rs1, self.vtype)
        if layout == _FMT_RD_IMM:
            return '%s %s, %d' % (mnemonic, self.rd, self.imm)
        if layout == _FMT_VECTOR_VI:
            return '%s %s, %s, %d' % (mnemonic, self.rd, self.rs2, self.imm)
        if layout == _FMT_VECTOR_ALU:
            return '%s %s, %s, %s' % (
                mnemonic, self.rd, self.rs2, self.rs1)
        if layout == _FMT_BRANCH:
            return '%s %s, %s, %d' % (
                mnemonic, self.rs1, self.rs2, self.imm)
        if layout == _FMT_UPPER_IMM:
            return '%s %s, 0x%x' % (mnemonic, self.rd, self.imm)
        if layout == _FMT_RD_RS1_IMM:
            return '%s %s, %s, %d' % (
                mnemonic, self.rd, self.rs1, self.imm)
        return mnemonic
