class CacheLine:
    def __init__(self, address, tag, data, last_used):
        self.address = address
        self.tag = tag
        self.data = data
        self.dirty = False
        self.last_used = last_used
