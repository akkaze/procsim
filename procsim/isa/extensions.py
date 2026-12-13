from enum import IntFlag
from typing import NamedTuple

from procsim.isa.opcode import FP_INSTRUCTIONS, VECTOR_INSTRUCTIONS, Opcode


class Extension(IntFlag):
    """RISC-V extension groups implemented by this simulator."""

    I = 1 << 0
    M = 1 << 1
    F = 1 << 2
    V = 1 << 3


class _LetterExtension(NamedTuple):
    """One ISA-string letter and the extension group it selects."""

    letter: str
    extension: Extension


class _OpcodeExtensions(NamedTuple):
    """The extension group that owns a set of opcodes."""

    extension: Extension
    opcodes: frozenset


_EXTENSION_BY_LETTER = {
    'i': Extension.I,
    'm': Extension.M,
    'f': Extension.F,
    'v': Extension.V,
}
_LETTER_EXTENSIONS = tuple(
    _LetterExtension(letter, extension)
    for letter, extension in _EXTENSION_BY_LETTER.items())

M_ALU = frozenset((
    Opcode.MUL, Opcode.MULH, Opcode.MULHSU, Opcode.MULHU,
    Opcode.DIV, Opcode.DIVU, Opcode.REM, Opcode.REMU,
))
_OPCODE_EXTENSIONS = (
    _OpcodeExtensions(Extension.M, M_ALU),
    _OpcodeExtensions(Extension.F, FP_INSTRUCTIONS),
    _OpcodeExtensions(Extension.V, VECTOR_INSTRUCTIONS),
)


class IsaSpec:
    """A parsed RV32 ISA string that gates extension-specific instructions.

    The canonical form follows Spike: ``rv32imfv`` selects the I, M, F, and V
    groups. Case and underscores are ignored, so ``RV32I_M_F`` is equivalent
    to ``rv32imf``.
    """

    def __init__(self, spec):
        if not isinstance(spec, str):
            raise TypeError('isa spec must be a string')
        text = spec.strip().lower()
        if text.startswith('rv64'):
            raise ValueError('only RV32 is supported: %r' % spec)
        if text.startswith('rv32'):
            text = text[4:]
        text = text.replace('_', '')
        extensions = Extension(0)
        for letter in text:
            extension = _EXTENSION_BY_LETTER.get(letter)
            if extension is None:
                raise ValueError(
                    'unsupported extension %r in ISA %r (supported: i, m, f, v)'
                    % (letter, spec))
            extensions |= extension
        if not extensions & Extension.I:
            raise ValueError('the I extension is required: %r' % spec)
        self.extensions = extensions

    def enabled(self, extension):
        return bool(self.extensions & extension)

    def required(self, opcode):
        for group in _OPCODE_EXTENSIONS:
            if opcode in group.opcodes:
                return group.extension
        return Extension.I

    def supports(self, opcode):
        return self.enabled(self.required(opcode))

    def check(self, opcode):
        extension = self.required(opcode)
        if not self.enabled(extension):
            raise ValueError(
                'instruction requires the %s extension, but the configured '
                'ISA is %s' % (extension.name, self))

    def __str__(self):
        letters = ''.join(entry.letter for entry in _LETTER_EXTENSIONS
                          if self.enabled(entry.extension))
        return 'rv32' + letters

    def __repr__(self):
        return 'IsaSpec(%r)' % str(self)

    def __eq__(self, other):
        return (isinstance(other, IsaSpec)
                and self.extensions == other.extensions)

    def __hash__(self):
        return hash(self.extensions)


DEFAULT_ISA = IsaSpec('rv32imfv')
