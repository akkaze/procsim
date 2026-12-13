from procsim.isa.opcode import Opcode

UINT32_MASK = 0xffffffff

LOAD_SIZES = {
    Opcode.LB: 1, Opcode.LH: 2, Opcode.LW: 4,
    Opcode.LBU: 1, Opcode.LHU: 2,
}
STORE_SIZES = {Opcode.SB: 1, Opcode.SH: 2, Opcode.SW: 4}
SIGNED_LOADS = frozenset((Opcode.LB, Opcode.LH, Opcode.LW))


def u32(value):
    return value & UINT32_MASK


def s32(value):
    value = u32(value)
    return value - 0x100000000 if value & 0x80000000 else value


def _signed_divide(operand_1, operand_2):
    dividend = s32(operand_1)
    divisor = s32(operand_2)
    if divisor == 0:
        return UINT32_MASK
    if dividend == -0x80000000 and divisor == -1:
        return 0x80000000
    quotient = abs(dividend) // abs(divisor)
    return -quotient if (dividend < 0) != (divisor < 0) else quotient


def _unsigned_divide(operand_1, operand_2):
    divisor = u32(operand_2)
    if divisor == 0:
        return UINT32_MASK
    return u32(operand_1) // divisor


def _signed_remainder(operand_1, operand_2):
    dividend = s32(operand_1)
    divisor = s32(operand_2)
    if divisor == 0:
        return dividend
    if dividend == -0x80000000 and divisor == -1:
        return 0
    remainder = abs(dividend) % abs(divisor)
    return -remainder if dividend < 0 else remainder


def _unsigned_remainder(operand_1, operand_2):
    divisor = u32(operand_2)
    if divisor == 0:
        return 0
    return u32(operand_1) % divisor


ALU_OPERATIONS = {
    Opcode.LUI: lambda operand_1, operand_2: operand_2,
    Opcode.AUIPC: lambda operand_1, operand_2: operand_1 + operand_2,
    Opcode.ADDI: lambda operand_1, operand_2: operand_1 + operand_2,
    Opcode.SLTI: lambda operand_1, operand_2: int(s32(operand_1) < s32(operand_2)),
    Opcode.SLTIU: lambda operand_1, operand_2: int(u32(operand_1) < u32(operand_2)),
    Opcode.XORI: lambda operand_1, operand_2: operand_1 ^ operand_2,
    Opcode.ORI: lambda operand_1, operand_2: operand_1 | operand_2,
    Opcode.ANDI: lambda operand_1, operand_2: operand_1 & operand_2,
    Opcode.SLLI: lambda operand_1, operand_2: operand_1 << operand_2,
    Opcode.SRLI: lambda operand_1, operand_2: u32(operand_1) >> operand_2,
    Opcode.SRAI: lambda operand_1, operand_2: s32(operand_1) >> operand_2,
    Opcode.ADD: lambda operand_1, operand_2: operand_1 + operand_2,
    Opcode.SUB: lambda operand_1, operand_2: operand_1 - operand_2,
    Opcode.SLL: lambda operand_1, operand_2: operand_1 << (operand_2 & 31),
    Opcode.SLT: lambda operand_1, operand_2: int(s32(operand_1) < s32(operand_2)),
    Opcode.SLTU: lambda operand_1, operand_2: int(u32(operand_1) < u32(operand_2)),
    Opcode.XOR: lambda operand_1, operand_2: operand_1 ^ operand_2,
    Opcode.SRL: lambda operand_1, operand_2: u32(operand_1) >> (operand_2 & 31),
    Opcode.SRA: lambda operand_1, operand_2: s32(operand_1) >> (operand_2 & 31),
    Opcode.OR: lambda operand_1, operand_2: operand_1 | operand_2,
    Opcode.AND: lambda operand_1, operand_2: operand_1 & operand_2,
    Opcode.MUL: lambda operand_1, operand_2: operand_1 * operand_2,
    Opcode.MULH: lambda operand_1, operand_2: (s32(operand_1) * s32(operand_2)) >> 32,
    Opcode.MULHSU: lambda operand_1, operand_2: (s32(operand_1) * u32(operand_2)) >> 32,
    Opcode.MULHU: lambda operand_1, operand_2: (u32(operand_1) * u32(operand_2)) >> 32,
    Opcode.DIV: _signed_divide,
    Opcode.DIVU: _unsigned_divide,
    Opcode.REM: _signed_remainder,
    Opcode.REMU: _unsigned_remainder,
    Opcode.FENCE: lambda operand_1, operand_2: 0,
}

BRANCH_OPERATIONS = {
    Opcode.BEQ: lambda operand_1, operand_2: operand_1 == operand_2,
    Opcode.BNE: lambda operand_1, operand_2: operand_1 != operand_2,
    Opcode.BLT: lambda operand_1, operand_2: s32(operand_1) < s32(operand_2),
    Opcode.BGE: lambda operand_1, operand_2: s32(operand_1) >= s32(operand_2),
    Opcode.BLTU: lambda operand_1, operand_2: u32(operand_1) < u32(operand_2),
    Opcode.BGEU: lambda operand_1, operand_2: u32(operand_1) >= u32(operand_2),
}
