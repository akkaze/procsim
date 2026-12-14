from procsim.core.clocked import Clocked
from procsim.core.logging import get_logger

log = get_logger('ramulator2')


class Ramulator2(Clocked):
    """Cycle-stepped Ramulator2 DRAM system with request-completion callbacks."""

    def __init__(self, config, memory):
        import ramulator

        scheduler_types = {
            'FRFCFS': ramulator.scheduler.FRFCFS,
            'FRFCFSRowHit': ramulator.scheduler.FRFCFSRowHit,
        }
        refresh_types = {
            'AllBank': ramulator.refresh_manager.AllBank,
            'HBM34PerBankRefresh': ramulator.refresh_manager.HBM34PerBankRefresh,
            'NoRefresh': ramulator.refresh_manager.NoRefresh,
            'PerBank': ramulator.refresh_manager.PerBank,
        }
        row_policy_types = {
            'ClosedCAP': ramulator.row_policy.ClosedCAP,
            'Open': ramulator.row_policy.Open,
        }
        mapper_types = {
            'ChRaBaRoCo': ramulator.addr_mapper.ChRaBaRoCo,
            'MOP4CLXOR': ramulator.addr_mapper.MOP4CLXOR,
            'PassThroughAddrMapper': ramulator.addr_mapper.PassThroughAddrMapper,
            'RITAddrMapper': ramulator.addr_mapper.RITAddrMapper,
            'RoBaRaCoCh': ramulator.addr_mapper.RoBaRaCoCh,
        }
        dram = ramulator.dram.DDR4(
            org_preset=config['org_preset'],
            timing_preset=config['timing_preset'],
            rank=config['rank'],
        )
        organization, _ = dram.resolve()
        if dram.data_payload_bytes is not None:
            self.transaction_bytes = dram.data_payload_bytes
        else:
            self.transaction_bytes = (
                dram.internal_prefetch_size * organization['channel_width'] // 8
            )
        controllers = [
            ramulator.controller.GenericDDR(
                dram=dram,
                scheduler=scheduler_types[config['scheduler']](),
                refresh_manager=refresh_types[config['refresh_manager']](),
                row_policy=row_policy_types[config['row_policy']](),
                addr_mapper=mapper_types[config['address_mapper']](),
                read_buffer_size=config['read_buffer_size'],
                write_buffer_size=config['write_buffer_size'],
            )
            for _ in range(config['channels'])
        ]
        memory_system = ramulator.memory_system.GenericDRAM(
            clock_ratio=1,
            controllers=controllers,
            channel_mapper=ramulator.channel_mapper.CacheLineInterleave(),
        )
        self.simulation = ramulator.InteractiveMemory(
            ramulator.frontend.External(clock_ratio=1), memory_system)
        self.memory = memory
        self.bursts = {}
        self.request_bursts = {}
        self.sequence = 0
        self.n_ticks = 0
        self.n_read_transactions = 0
        self.n_write_transactions = 0

        # DRAM frequency is fully determined by the timing preset (tCK);
        # frequency_mhz in the config is no longer required. If supplied, it
        # is validated against the preset for safety.
        self.frequency_mhz = 1000.0 / self.simulation.tck_ns()
        configured_frequency_mhz = config.get('frequency_mhz')
        if configured_frequency_mhz is not None:
            error = abs(self.frequency_mhz - configured_frequency_mhz) / self.frequency_mhz
            if error > 0.01:
                raise ValueError(
                    'ramulator2 frequency_mhz (%s) does not match timing preset (%s MHz)'
                    % (configured_frequency_mhz, self.frequency_mhz)
                )

    def send(self, uid, address, is_write, size_bytes):
        if uid not in self.bursts:
            chunks = []
            offset = 0
            while offset < size_bytes:
                chunk_bytes = min(size_bytes - offset, self.transaction_bytes)
                chunks.append({
                    'id': self.sequence,
                    'address': address + offset,
                    'size_bytes': chunk_bytes,
                })
                self.sequence += 1
                offset += chunk_bytes
            self.bursts[uid] = {
                'chunks': chunks,
                'next_chunk': 0,
                'remaining': len(chunks),
            }
            log.debug('ramulator2.burst_accept',
                      burst_id=uid,
                      address=address,
                      write=is_write,
                      size_bytes=size_bytes,
                      chunks=len(chunks))

        burst = self.bursts[uid]
        chunks = burst['chunks']
        while burst['next_chunk'] < len(chunks):
            chunk = chunks[burst['next_chunk']]
            if not self.simulation.send(chunk['id'], chunk['address'], is_write,
                                        chunk['size_bytes']):
                log.debug('ramulator2.chunk_blocked',
                          burst_id=uid,
                          request_id=chunk['id'])
                return False
            self.request_bursts[chunk['id']] = uid
            if is_write:
                self.n_write_transactions += 1
            else:
                self.n_read_transactions += 1
            burst['next_chunk'] += 1
            log.debug('ramulator2.chunk_accept',
                      burst_id=uid,
                      request_id=chunk['id'],
                      address=chunk['address'],
                      write=is_write,
                      size_bytes=chunk['size_bytes'])
        return True

    def operate(self):
        self.simulation.tick()
        self.n_ticks += 1
        for request_id in self.simulation.take_completions():
            uid = self.request_bursts.pop(request_id)
            burst = self.bursts[uid]
            burst['remaining'] -= 1
            log.debug('ramulator2.chunk_complete',
                      burst_id=uid,
                      request_id=request_id,
                      remaining=burst['remaining'])
            if burst['remaining'] == 0:
                del self.bursts[uid]
                self.memory.dram_complete(uid)

    def trigger(self):
        pass

    def finalize(self):
        self.simulation.finalize()

    @property
    def stats(self) -> object:
        return self.simulation.stats
