import os

from procsim.isa.instruction import RiscvInstruction
from procsim.isa.opcode import Opcode

try:
    from procsim.isa import _procsim_accel as _native  # type: ignore[attr-defined]
except (ImportError, AttributeError):  # pragma: no cover - optional module
    _native = None

LUI = 0
AUIPC = 1

ERR_COMPRESSED = 1
ERR_UNSUPPORTED_VECTOR = 2
ERR_MASKED_VECTOR = 3
ERR_VECTOR_LOAD_ENCODING = 4
ERR_MASKED_VECTOR_LOAD = 5
ERR_VECTOR_STORE_ENCODING = 6
ERR_MASKED_VECTOR_STORE = 7
ERR_ILLEGAL = 8
ERR_FP_ENCODING = 9

# Rust opcode ids follow the declaration order of the Opcode enum.
OPCODES = tuple(Opcode)

available = (_native is not None
             and not os.environ.get('PROCSIM_NO_ACCEL'))


def _message(error, word, pc):
    if error == ERR_COMPRESSED:
        return 'compressed instructions are not supported: 0x%08x' % word
    if error == ERR_UNSUPPORTED_VECTOR:
        return 'unsupported vector instruction 0x%08x' % word
    if error == ERR_MASKED_VECTOR:
        return 'masked vector operations are not supported: 0x%08x' % word
    if error == ERR_VECTOR_LOAD_ENCODING:
        return 'unsupported vector load encoding 0x%08x' % word
    if error == ERR_MASKED_VECTOR_LOAD:
        return 'masked vector loads are not supported: 0x%08x' % word
    if error == ERR_VECTOR_STORE_ENCODING:
        return 'unsupported vector store encoding 0x%08x' % word
    if error == ERR_MASKED_VECTOR_STORE:
        return 'masked vector stores are not supported: 0x%08x' % word
    if error == ERR_FP_ENCODING:
        return 'unsupported floating-point encoding 0x%08x' % word
    return 'illegal instruction 0x%08x at pc 0x%08x' % (word, pc)


def decode(word, pc):
    """Decode with the Rust kernel, raising the same errors as Python."""
    decoded = _native.decode(word)
    if decoded.error is not None:
        raise ValueError(_message(decoded.error, word, pc))
    imm = decoded.imm
    if decoded.op in (LUI, AUIPC) and imm < 0:
        imm += 1 << 32
    return RiscvInstruction(
        OPCODES[decoded.op], pc,
        rd=decoded.rd,
        rs1=decoded.rs1,
        rs2=decoded.rs2,
        rs3=decoded.rs3,
        imm=imm,
        raw=word,
        vtype=decoded.vtype,
    )
