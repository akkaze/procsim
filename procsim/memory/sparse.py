ADDRESS_SPACE_BYTES = 1 << 32


class SparseMemory:
    """Byte-addressed sparse memory with an RV32 address space.

    Unwritten bytes read as zero, so ELF segments can be mapped anywhere in
    the 32-bit address space without allocating the entire range.
    """

    is_timed = False

    def __init__(self, size_bytes=ADDRESS_SPACE_BYTES):
        if size_bytes < 1 or size_bytes > ADDRESS_SPACE_BYTES:
            raise ValueError('memory size must be in [1, 2**32]')
        self.size_bytes = size_bytes
        self.memory = {}

    def __len__(self):
        return self.size_bytes

    def __getitem__(self, address):
        self._validate_address(address, 1)
        return self.memory.get(address, 0)

    def __setitem__(self, address, value):
        self._validate_address(address, 1)
        self._validate_value(value, 1)
        if value:
            self.memory[address] = value
        else:
            self.memory.pop(address, None)

    def read(self, address, size):
        """Return size little-endian bytes at address as an integer."""
        self._validate_address(address, size)
        value = 0
        for offset in range(size):
            value |= self.memory.get(address + offset, 0) << (8 * offset)
        return value

    def write(self, address, value, size):
        """Write the low size bytes of value at address little-endian."""
        self._validate_address(address, size)
        self._validate_value(value, size)
        for offset in range(size):
            byte = (value >> (8 * offset)) & 0xff
            if byte:
                self.memory[address + offset] = byte
            else:
                self.memory.pop(address + offset, None)

    def _validate_address(self, address, size):
        if not isinstance(address, int):
            raise TypeError('memory address must be an integer')
        if not isinstance(size, int):
            raise TypeError('access size must be an integer')
        if size < 1:
            raise ValueError('access size must be >= 1')
        if not 0 <= address or address + size > self.size_bytes:
            raise IndexError('memory address %r out of range' % address)

    @staticmethod
    def _validate_value(value, size):
        if not isinstance(value, int):
            raise TypeError('memory value must be an integer')
        if not 0 <= value < (1 << (8 * size)):
            raise ValueError('value %r does not fit in %d bytes' % (value, size))
