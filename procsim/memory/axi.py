from typing import NamedTuple

from procsim.core.clocked import Clocked
from procsim.core.logging import get_logger

log = get_logger('axi')


class _PendingResponse(NamedTuple):
    """A burst whose response is due, with its owning transaction."""

    transaction_id: int
    transaction: dict
    burst: dict


class AXI4MemoryPort(Clocked):
    """AXI4 read/write port with INCR and critical-word-first WRAP bursts."""

    def __init__(self, config, access_size_bytes):
        self.access_size_bytes = access_size_bytes
        self.max_outstanding = config['max_outstanding_requests']
        self.max_burst_beats = config['max_burst_beats']
        self.request_latency = config['request_latency_cycles']
        self.response_latency = config['response_latency_cycles']
        self.address_width_bits = config['address_width_bits']
        self.data_width_bits = config['data_width_bits']
        if self.max_outstanding < 1:
            raise ValueError('AXI max_outstanding_requests must be >= 1')
        if not 1 <= self.max_burst_beats <= 256:
            raise ValueError('AXI max_burst_beats must be in [1, 256]')
        if self.address_width_bits < 1 or self.data_width_bits < 8:
            raise ValueError('AXI address width must be positive and data width >= 8')
        if self.data_width_bits % 8 != 0:
            raise ValueError('AXI data width must be a multiple of 8')
        self.beat_bytes = self.data_width_bits // 8
        self.memory = None
        self.transactions = {}
        self.bursts = {}
        self.request_ids = {}
        self.completed = set()
        self.sequence = 0
        self.n_ticks = 0
        self.n_accepted = 0
        self.n_read_requests = 0
        self.n_write_requests = 0
        self.n_sent = 0
        self.n_blocked = 0
        self.n_bursts = 0
        self.n_burst_beats = 0
        self.n_read_bursts = 0
        self.n_write_bursts = 0
        self.n_read_beats = 0
        self.n_write_beats = 0
        self.n_wrap_bursts = 0

    def connect(self, memory):
        self.memory = memory

    def accept(self, instruction, size_bytes=None):
        if len(self.transactions) >= self.max_outstanding:
            self.n_blocked += 1
            return False
        uid = instruction.uid
        if uid in self.request_ids:
            raise ValueError('duplicate AXI request ID %r' % uid)
        if size_bytes is None:
            size_bytes = self.access_size_bytes
        if size_bytes < 1:
            raise ValueError('AXI request size must be >= 1')

        burst_type = instruction.burst_type
        if burst_type not in ('INCR', 'WRAP'):
            raise ValueError('unsupported AXI burst type %r' % burst_type)
        if burst_type == 'WRAP' and instruction.is_write:
            raise ValueError('AXI WRAP is supported only for cache-line reads')

        transaction_id = self.sequence
        self.sequence += 1
        address = instruction.address
        bursts = []
        if burst_type == 'WRAP':
            bursts.append(self._create_burst(
                uid, instruction.is_write, address, size_bytes, burst_type))
        else:
            remaining = size_bytes
            while remaining:
                burst_bytes = min(
                    remaining,
                    self.max_burst_beats * self.beat_bytes,
                    4096 - address % 4096,
                )
                bursts.append(self._create_burst(
                    uid, instruction.is_write, address, burst_bytes))
                address += burst_bytes
                remaining -= burst_bytes

        self.request_ids[uid] = transaction_id
        self.transactions[transaction_id] = {
            'write': instruction.is_write,
            'bursts': bursts,
            'sequence': transaction_id,
        }
        self.n_accepted += 1
        if instruction.is_write:
            self.n_write_requests += 1
        else:
            self.n_read_requests += 1
        log.debug('axi.accept',
                  uid=uid,
                  transaction_id=transaction_id,
                  write=instruction.is_write,
                  size_bytes=size_bytes,
                  bursts=len(bursts))
        return True

    def _create_burst(self, uid, write, address, size_bytes, burst_type='INCR'):
        beats = (size_bytes + self.beat_bytes - 1) // self.beat_bytes
        if burst_type == 'WRAP':
            if size_bytes & (size_bytes - 1):
                raise ValueError('WRAP window must be a power of two')
            if beats == 1:
                burst_type = 'INCR'
            elif beats not in (2, 4, 8, 16):
                raise ValueError('WRAP bursts must contain 2, 4, 8, or 16 beats')
            elif beats > self.max_burst_beats:
                raise ValueError('WRAP burst exceeds max_burst_beats')

        burst_id = self.sequence
        self.sequence += 1
        dram_address = address
        if burst_type == 'WRAP':
            critical_address = address - address % self.beat_bytes
            line_address = critical_address - critical_address % size_bytes
            offset = critical_address - line_address
            beat_addresses = [line_address + (offset + index * self.beat_bytes)
                              % size_bytes for index in range(beats)]
            address = beat_addresses[0]
            dram_address = line_address
            self.n_wrap_bursts += 1
        else:
            beat_addresses = [address + index * self.beat_bytes
                              for index in range(beats)]

        burst = {
            'id': burst_id,
            'address': address,
            'dram_address': dram_address,
            'beat_addresses': beat_addresses,
            'burst_type': burst_type,
            'axlen': beats - 1,
            'axsize': self.beat_bytes.bit_length() - 1,
            'write': write,
            'size_bytes': size_bytes,
            'beats': beats,
            'request_delay': self.request_latency,
            'response_delay': None,
            'beats_sent': 0,
            'sent': False,
            'dram_complete': False,
            'response_done': False,
            'sequence': burst_id,
        }
        self.bursts[burst_id] = burst
        self.n_bursts += 1
        self.n_burst_beats += beats
        if write:
            self.n_write_bursts += 1
            self.n_write_beats += beats
        else:
            self.n_read_bursts += 1
            self.n_read_beats += beats
        log.debug('axi.burst_create',
                  uid=uid,
                  burst_id=burst_id,
                  address=address,
                  write=write,
                  burst_type=burst_type,
                  size_bytes=size_bytes,
                  beats=beats)
        return burst

    def dram_complete(self, burst_id):
        burst = self.bursts[burst_id]
        burst['dram_complete'] = True
        burst['response_delay'] = self.response_latency
        log.debug('axi.dram_complete', burst_id=burst_id)

    def complete(self, uid):
        if uid not in self.request_ids:
            return False
        transaction_id = self.request_ids[uid]
        if transaction_id not in self.completed:
            return False
        self.completed.remove(transaction_id)
        del self.request_ids[uid]
        return True

    def beat_complete(self, uid, address, size_bytes=4):
        """Return whether all beats needed by an access have arrived."""
        if uid not in self.request_ids:
            return False
        transaction_id = self.request_ids[uid]
        transaction = self.transactions.get(transaction_id)
        if transaction is None:
            return False
        end_address = address + size_bytes - 1
        for burst in transaction['bursts']:
            required = []
            for index, beat_address in enumerate(burst['beat_addresses']):
                beat_end = beat_address + self.beat_bytes - 1
                if address <= beat_end and end_address >= beat_address:
                    required.append(index)
            if required:
                return all(burst['beats_sent'] > index for index in required)
        return False

    def operate(self):
        self.n_ticks += 1

        responses = []
        requests = []
        for transaction_id, transaction in self.transactions.items():
            for burst in transaction['bursts']:
                if burst['response_delay'] is not None and not burst['response_done']:
                    burst['response_delay'] -= 1
                if (burst['sent'] and burst['dram_complete']
                        and not burst['response_done'] and burst['response_delay'] <= 0):
                    responses.append(_PendingResponse(
                        transaction_id, transaction, burst))
                if not burst['sent'] and burst['beats_sent'] == 0:
                    burst['request_delay'] -= 1
                if not burst['sent'] and burst['request_delay'] <= 0:
                    requests.append(burst)

        if responses:
            pending = min(responses, key=lambda item: item.burst['sequence'])
            transaction_id = pending.transaction_id
            transaction = pending.transaction
            burst = pending.burst
            if burst['write']:
                burst['response_done'] = True
                log.debug('axi.b', burst_id=burst['id'])
            else:
                burst['beats_sent'] += 1
                log.debug('axi.r',
                          burst_id=burst['id'],
                          address=burst['beat_addresses'][burst['beats_sent'] - 1],
                          burst_type=burst['burst_type'],
                          beat=burst['beats_sent'],
                          beats=burst['beats'],
                          last=burst['beats_sent'] == burst['beats'])
                if burst['beats_sent'] == burst['beats']:
                    burst['response_done'] = True
            if burst['response_done'] and all(
                    item['response_done'] for item in transaction['bursts']):
                del self.transactions[transaction_id]
                for item in transaction['bursts']:
                    del self.bursts[item['id']]
                self.completed.add(transaction_id)
                log.debug('axi.transaction_complete', transaction_id=transaction_id)

        if not requests:
            return
        burst = min(requests, key=lambda item: item['sequence'])
        if not burst['write']:
            if self.memory.send(burst['id'], burst['dram_address'], False,
                                burst['size_bytes']):
                burst['sent'] = True
                self.n_sent += 1
                log.debug('axi.ar',
                          burst_id=burst['id'],
                          address=burst['address'],
                          size_bytes=burst['size_bytes'],
                          beats=burst['beats'],
                          burst_type=burst['burst_type'])
            else:
                self.n_blocked += 1
                log.debug('axi.ar_blocked', burst_id=burst['id'])
            return

        last = burst['beats_sent'] + 1 == burst['beats']
        if last and not self.memory.send(burst['id'], burst['dram_address'], True,
                                         burst['size_bytes']):
            self.n_blocked += 1
            log.debug('axi.w_blocked', burst_id=burst['id'])
            return
        if burst['beats_sent'] == 0:
            log.debug('axi.aw',
                      burst_id=burst['id'],
                      address=burst['address'],
                      size_bytes=burst['size_bytes'],
                      beats=burst['beats'])
        burst['beats_sent'] += 1
        log.debug('axi.w',
                  burst_id=burst['id'],
                  beat=burst['beats_sent'],
                  beats=burst['beats'],
                  last=last)
        if last:
            burst['sent'] = True
            self.n_sent += 1

    def trigger(self):
        pass

    @property
    def average_burst_length(self) -> float:
        return self.n_burst_beats / self.n_bursts if self.n_bursts else 0.0

