"""RISC-V ISA string parser, modelled after Spike's ``isa_parser_t``.

An ISA string (e.g. ``rv32imfv`` or ``rv32imfc_zicsr_zifencei_zve32x_zvl128b``)
selects which instruction groups the simulator may execute.  Strings follow the
canonical RISC-V naming convention: the base (``rv32``/``rv64``), single-letter
extensions in canonical order, then multi-letter ``Z``/``S``/``X`` extensions
separated by underscores.

Each known extension is described by an :class:`_ExtensionInfo` record listing
the ``Extension`` bits it enables and the names of other extensions it implies
(recursively enabled), mirroring Spike's ``extension_infos[]`` table.
"""

from dataclasses import dataclass
from enum import IntFlag
from typing import FrozenSet, NamedTuple, Optional

from procsim.isa.opcode import (
    FP_INSTRUCTIONS,
    Opcode,
    VECTOR_INSTRUCTIONS,
)

CANONICAL_ORDER = 'imafdqc bpvh'  # spike: "mafdqcbpvh" after base i/e

SINGLE_LETTER_EXTENSIONS = set('imafdqc bpvh'.replace(' ', ''))

DEFAULT_ISA = 'rv32imfv'

# M-extension (integer multiplication/division) opcodes.
M_ALU = frozenset((
    Opcode.MUL, Opcode.MULH, Opcode.MULHSU, Opcode.MULHU,
    Opcode.DIV, Opcode.DIVU, Opcode.REM, Opcode.REMU,
))


class Extension(IntFlag):
    """Bitset of enabled RISC-V extensions.

    Single-letter extensions occupy the low bits; ``Z`` sub-extensions are
    assigned higher bits.  This mirrors Spike's ``isa_extension_t`` enum, where
    single letters use their ASCII value and ``Z`` extensions use ``EXT_Z*``
    constants in a ``std::bitset``.
    """

    I = 1 << 0
    M = 1 << 1
    F = 1 << 2
    V = 1 << 3
    # Z-extensions
    ZICSR = 1 << 4
    ZVE32X = 1 << 5
    ZVL32B = 1 << 6
    ZVL64B = 1 << 7
    ZVL128B = 1 << 8
    ZVL256B = 1 << 9
    ZVL512B = 1 << 10
    ZVL1024B = 1 << 11


class _ExtensionInfo(NamedTuple):
    """Spike-style extension descriptor.

    Attributes:
        name: Lowercase extension name (``"i"``, ``"zicsr"``, ``"zvl128b"``).
        enables: ``Extension`` bits set directly by this extension.
        implies: Names of extensions recursively enabled.
    """

    name: str
    enables: FrozenSet[Extension]
    implies: tuple


_EXTENSION_INFOS = (
    _ExtensionInfo('i', frozenset({Extension.I}), ()),
    _ExtensionInfo('e', frozenset({Extension.I}), ()),
    _ExtensionInfo('m', frozenset({Extension.M}), ()),
    _ExtensionInfo('f', frozenset({Extension.F}), ('zicsr',)),
    # V implies the integer e32 subset procsim implements plus a 128-bit VLEN.
    _ExtensionInfo('v', frozenset({Extension.V}), ('zve32x', 'zvl128b')),
    _ExtensionInfo('zicsr', frozenset({Extension.ZICSR}), ()),
    _ExtensionInfo('zve32x', frozenset({Extension.ZVE32X}), ('zicsr', 'zvl32b')),
    _ExtensionInfo('zvl32b', frozenset({Extension.ZVL32B}), ()),
    _ExtensionInfo('zvl64b', frozenset({Extension.ZVL64B}), ()),
    _ExtensionInfo('zvl128b', frozenset({Extension.ZVL128B}), ()),
    _ExtensionInfo('zvl256b', frozenset({Extension.ZVL256B}), ()),
    _ExtensionInfo('zvl512b', frozenset({Extension.ZVL512B}), ()),
    _ExtensionInfo('zvl1024b', frozenset({Extension.ZVL1024B}), ()),
)

_EXTENSION_INFO_BY_NAME = {info.name: info for info in _EXTENSION_INFOS}

# Opcode -> Extension(s) required for execution.  Instructions that require
# multiple alternatives map to a tuple; any enabled member suffices.
_OPCODE_EXTENSIONS = {
    **{op: Extension.M for op in M_ALU},
    **{op: Extension.F for op in FP_INSTRUCTIONS},
    **{op: Extension.ZVE32X for op in VECTOR_INSTRUCTIONS},
}


def _parse_zvl(name: str) -> Optional[int]:
    """Return the VLEN bits from a ``ZvlNNNb`` name, or ``None``."""
    if not name.startswith('zvl') or not name.endswith('b'):
        return None
    try:
        return int(name[3:-1])
    except ValueError:
        return None


def _parse_zve(name: str) -> Optional[int]:
    """Return the ELEN bits from a ``ZveNNx/f/d`` name, or ``None``."""
    if not name.startswith('zve'):
        return None
    suffix = name[3:]
    digits = ''
    for ch in suffix:
        if ch.isdigit():
            digits += ch
        else:
            break
    if not digits or suffix[len(digits):] not in ('x', 'f', 'd'):
        return None
    elen = int(digits)
    if elen not in (8, 16, 32, 64):
        return None
    return elen


@dataclass
class IsaParser:
    """Parsed RISC-V ISA configuration, mirroring Spike's ``isa_parser_t``.

    Attributes:
        isa_string: Canonical lower-case ISA string.
        extensions: Enabled :class:`Extension` bits.
        vlen: Vector register length in bits (from ``Zvl*b``).
        elen: Maximum element width in bits (from ``Zve*``).
        xlen: Integer register width (``32`` or ``64``).
    """

    isa_string: str
    extensions: Extension
    vlen: int = 0
    elen: int = 0
    xlen: int = 32

    @classmethod
    def parse(cls, isa_string: str) -> 'IsaParser':
        """Parse a RISC-V ISA string into an :class:`IsaParser`."""
        text = (isa_string or DEFAULT_ISA).lower().strip()
        if not text:
            raise ValueError('ISA string must not be empty')

        if text.startswith('rv32'):
            xlen = 32
            rest = text[4:]
        elif text.startswith('rv64'):
            raise ValueError('RV64 is not implemented; only RV32 is supported')
        elif text.startswith('rv'):
            raise ValueError(
                'ISA strings must begin with RV32 (RV64 is not supported)'
            )
        else:
            xlen = 32
            rest = text
            text = 'rv32' + text

        if not rest:
            raise ValueError('ISA string must declare at least the I extension')

        extensions = Extension(0)
        vlen = 0
        elen = 0
        seen_single = []
        _visited: set = set()

        def add(name: str) -> None:
            nonlocal vlen, elen, extensions
            info = _EXTENSION_INFO_BY_NAME.get(name)
            if info is None:
                raise ValueError('unsupported ISA extension: %s' % name)
            enabled = Extension(0)
            for bit in info.enables:
                enabled |= bit
            extensions |= enabled
            for implied in info.implies:
                if implied not in _visited:
                    _visited.add(implied)
                    add(implied)
            parsed_vlen = _parse_zvl(name)
            if parsed_vlen is not None:
                vlen = max(vlen, parsed_vlen)
            parsed_elen = _parse_zve(name)
            if parsed_elen is not None:
                elen = max(elen, parsed_elen)

        # First character must be a base extension (I or E).
        if rest[0] not in ('i', 'e'):
            raise ValueError('ISA base must be I or E, got %r' % rest[0])
        base = rest[0]
        _visited.add(base)
        add(base)
        seen_single.append(base)

        # Split the remainder into the single-letter run and the multi-letter
        # tail.  Single-letter extensions are the canonical set IMAFDQCBPVH;
        # any other character (z/s/x, digit, underscore) ends that run.
        canonical = CANONICAL_ORDER.replace(' ', '')
        single_run_end = 1
        while (single_run_end < len(rest)
               and rest[single_run_end] in canonical):
            single_run_end += 1

        # Validate canonical order and enable single-letter extensions.
        for ch in rest[1:single_run_end]:
            if canonical.index(ch) < canonical.index(seen_single[-1]):
                raise ValueError(
                    "extension '%s' appears too late in ISA string" % ch
                )
            _visited.add(ch)
            add(ch)
            seen_single.append(ch)

        # Multi-letter Z/S/X extensions are separated by underscores, matching
        # Spike's parser.  A leading underscore (after the single-letter run)
        # is optional.
        multi_tail = rest[single_run_end:]
        if multi_tail.startswith('_'):
            multi_tail = multi_tail[1:]
        for token in multi_tail.split('_'):
            if not token:
                continue
            if token in _visited:
                continue
            _visited.add(token)
            add(token)

        return cls(
            isa_string=text.replace('_', ''),
            extensions=extensions,
            vlen=vlen,
            elen=elen,
            xlen=xlen,
        )

    def __contains__(self, ext: object) -> bool:
        return bool(self.extensions & ext) if isinstance(ext, Extension) else False

    def check(self, opcode: Opcode) -> None:
        """Raise ``ValueError`` if ``opcode`` needs a disabled extension."""
        required = _OPCODE_EXTENSIONS.get(opcode)
        if required is None:
            return
        if not bool(self.extensions & required):
            raise ValueError(
                'instruction %s requires disabled ISA extension' % opcode.name
            )

    def has(self, ext: Extension) -> bool:
        """Return whether an :class:`Extension` bit is enabled."""
        return bool(self.extensions & ext)
