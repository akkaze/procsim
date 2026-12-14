class CacheLine:
    address: int
    tag: int
    data: list[int]
    dirty: bool
    last_used: int

    def __init__(self, address: int, tag: int, data: list[int],
                 last_used: int) -> None:
        self.address = address
        self.tag = tag
        self.data = data
        self.dirty = False
        self.last_used = last_used
