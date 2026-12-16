from procsim.backend.units.branch_unit import BranchUnit
from procsim.backend.broadcast_bus import BroadcastBus
from procsim.backend.units.fp_unit import FpUnit
from procsim.backend.units.integer_unit import IntegerUnit
from procsim.backend.queues.load_store_queue import LoadStoreQueue
from procsim.backend.reorder_buffer import ReorderBuffer
from procsim.backend.queues.reservation_station import ReservationStation
from procsim.backend.units.vector_unit import VectorUnit
from procsim.branch.dynamic.branch_history_table import BranchHistoryTable
from procsim.branch.dynamic.gshare import GShare
from procsim.branch.static.always_taken import AlwaysTaken
from procsim.branch.static.back_taken_forward_not import BackTakenForwardNot
from procsim.branch.static.never_taken import NeverTaken
from procsim.core.pipeline_timing import PipelineTiming
from procsim.cpu.cache import L1Cache
from procsim.cpu.fp_register_file import FpRegisterFile
from procsim.cpu.register_file import RegisterFile
from procsim.cpu.vector_register_file import VectorRegisterFile
from procsim.frontend.decode import Decode
from procsim.frontend.fetch import Fetch
from procsim.frontend.stage_queue import StageQueue
from procsim.isa.isa_parser import IsaParser
from procsim.isa.scalar import s32
from procsim.isa.vector import ELEN, VLEN


class ProcessorOptions:
    """Runtime overrides applied while building a Processor."""

    def __init__(self, superscalar_width=None, capacity=None,
                 n_branch_units=None, n_integer_units=None,
                 branch_history_table=None, always_taken=False,
                 never_taken=False, back_taken_forward_not=False,
                 data_forwarding=True, bypassing=True, isa=None):
        self.superscalar_width = superscalar_width
        self.capacity = capacity
        self.n_branch_units = n_branch_units
        self.n_integer_units = n_integer_units
        self.branch_history_table = branch_history_table
        self.always_taken = always_taken
        self.never_taken = never_taken
        self.back_taken_forward_not = back_taken_forward_not
        self.data_forwarding = data_forwarding
        self.bypassing = bypassing
        self.isa = isa


class Processor:
    """Superscalar out-of-order RV32IM/RV32F/RVV CPU with local L1I/L1D caches.

    The clock, main memory, AXI port, and timed memory path belong to the SoC
    and are injected here. This class only builds and registers CPU-local
    components.
    """

    def __init__(self, program, config, clock, backing, memory, options=None):
        self.program = program
        self.config = config
        self.clock = clock
        self.backing = backing
        self.memory = memory
        self.options = options or ProcessorOptions()
        self.isa = IsaParser.parse(self.options.isa
                                   or config['cpu'].get('isa', 'rv32imfv'))
        self.timing = PipelineTiming.from_config(config)

        init_values = {'x%d' % index: 0 for index in range(32)}
        self.register_file = RegisterFile(
            32, gpr_prefix='x', init_values=init_values)
        self.register_file.configure(n_banks=config['register_file']['n_banks'],
                                     read_ports=config['register_file']['read_ports'],
                                     write_ports=config['register_file']['write_ports'])
        self.vector_register_file = VectorRegisterFile(
            32, vlmax=(self.isa.vlen or VLEN) // (self.isa.elen or ELEN))
        self.vector_register_file.configure(
            n_banks=config['vector_register_file']['n_banks'],
            read_ports=config['vector_register_file']['read_ports'],
            write_ports=config['vector_register_file']['write_ports'])
        self.fp_register_file = FpRegisterFile(32)
        self.fp_register_file.configure(
            n_banks=config['fp_register_file']['n_banks'],
            read_ports=config['fp_register_file']['read_ports'],
            write_ports=config['fp_register_file']['write_ports'])
        self.register_file['pc'] = program.entry
        self.register_file['x2'] = program.stack_pointer

        # L1 caches are CPU-local and connect to the SoC through the timed path.
        self.l1d = L1Cache('l1d', config['l1d'], backing, memory, clock)
        self.l1i = L1Cache('l1i', config['l1i'], backing, memory, clock,
                           read_only=True)

        self.broadcast_bus = BroadcastBus()

        self.branch_units = [BranchUnit(self.broadcast_bus)
                             for _ in range(self._cpu_option('n_branch_units'))]
        self.integer_units = [IntegerUnit(self.broadcast_bus)
                              for _ in range(self._cpu_option('n_integer_units'))]
        self.vector_units = [VectorUnit(self.broadcast_bus)
                             for _ in range(config['cpu'].get('n_vector_units', 1))]
        self.fp_units = [FpUnit(self.broadcast_bus)
                         for _ in range(config['cpu'].get('n_fp_units', 1))]

        self.reservation_station = ReservationStation(
            capacity=self._capacity('reservation_station'),
            width=self._width('reservation_station'))

        self.load_store_queue = LoadStoreQueue(
            self.l1d,
            self.broadcast_bus,
            capacity=self._capacity('load_store_queue'),
            width=self._width('load_store_queue'),
            data_forwarding=(config['load_store_queue']['data_forwarding']
                             and self.options.data_forwarding),
            bypassing=(config['load_store_queue']['bypassing']
                       and self.options.bypassing))

        self.branch_predictor = self._create_branch_predictor()
        self.reorder_buffer = ReorderBuffer(
            self.register_file,
            self.reservation_station,
            self.load_store_queue,
            branch_predictor=self.branch_predictor,
            capacity=self._capacity('reorder_buffer'),
            width=self._width('reorder_buffer'),
            vector_register_file=self.vector_register_file,
            fp_register_file=self.fp_register_file,
            broadcast_bus=self.broadcast_bus,
            timing=self.timing,
            vlen=self.isa.vlen or VLEN,
            elen=self.isa.elen or ELEN)

        self.decode = Decode(self.reorder_buffer,
                             capacity=self._capacity('decode'),
                             width=self._width('decode'),
                             isa=self.isa,
                             depth=1,
                             stage_latency=self.timing.stage_latency)

        # Extra front-end pipeline registers between Fetch and Decode. The
        # configured pipeline_depth counts the Decode stage itself, so only
        # pipeline_depth - 1 registers are inserted.
        self.stage_queue = None
        front_end_queue = self.decode
        if self.timing.pipeline_depth > 1:
            self.stage_queue = StageQueue(
                self.decode,
                stages=self.timing.pipeline_depth - 1,
                width=self._width('decode'),
                stage_latency=self.timing.stage_latency)
            front_end_queue = self.stage_queue

        self.fetch = Fetch(self.register_file,
                           backing,
                           front_end_queue,
                           self.branch_predictor,
                           width=self._width('fetch'),
                           instruction_cache=self.l1i,
                           isa=self.isa,
                           outstanding_requests=config['fetch'].get(
                               'outstanding_requests', 1),
                           prefetch_next_line=config['fetch'].get(
                               'prefetch_next_line', False))

        # Add additional connections.
        self.broadcast_bus.subscribe(self.reservation_station)
        self.broadcast_bus.subscribe(self.load_store_queue)
        self.broadcast_bus.subscribe(self.reorder_buffer)

        for branch_unit in self.branch_units:
            self.reservation_station.register(branch_unit)
        for integer_unit in self.integer_units:
            self.reservation_station.register(integer_unit)
        for vector_unit in self.vector_units:
            self.reservation_station.register(vector_unit)
        for fp_unit in self.fp_units:
            self.reservation_station.register(fp_unit)

        # CPU-local components inherit the CPU clock when their config omits
        # frequency_mhz; Clock.register treats None as the CPU frequency.
        self.clock.register(self.l1i, config['l1i'].get('frequency_mhz'))
        self.clock.register(self.l1d, config['l1d'].get('frequency_mhz'))
        for branch_unit in self.branch_units:
            self.clock.register(branch_unit,
                                config['branch_unit'].get('frequency_mhz'))
        for integer_unit in self.integer_units:
            self.clock.register(integer_unit,
                                config['integer_unit'].get('frequency_mhz'))
        for vector_unit in self.vector_units:
            self.clock.register(
                vector_unit, config['vector_unit'].get('frequency_mhz'))
        for fp_unit in self.fp_units:
            self.clock.register(
                fp_unit, config['fp_unit'].get('frequency_mhz'))
        self.clock.register(self.reservation_station,
                            config['reservation_station'].get('frequency_mhz'))
        self.clock.register(self.load_store_queue,
                            config['load_store_queue'].get('frequency_mhz'))
        self.clock.register(self.register_file,
                            config['register_file'].get('frequency_mhz'))
        self.clock.register(
            self.vector_register_file,
            config['vector_register_file'].get('frequency_mhz'))
        self.clock.register(
            self.fp_register_file,
            config['fp_register_file'].get('frequency_mhz'))
        self.clock.register(self.reorder_buffer,
                            config['reorder_buffer'].get('frequency_mhz'))
        self.clock.register(self.decode, config['decode'].get('frequency_mhz'))
        if self.stage_queue is not None:
            self.clock.register(self.stage_queue,
                                config['decode'].get('frequency_mhz'))
        self.clock.register(self.fetch, config['fetch'].get('frequency_mhz'))

        self.reorder_buffer.set_pipeline_flush_root(self.fetch)

    @property
    def superscalar_width(self) -> int:
        return self._cpu_option('superscalar_width')

    def console_output(self):
        return 'pc: 0x%08x a0: %d' % (self.register_file['pc'],
                                     s32(self.register_file['x10']))

    def _cpu_option(self, name):
        cli_values = {
            'superscalar_width': self.options.superscalar_width,
            'capacity': self.options.capacity,
            'n_branch_units': self.options.n_branch_units,
            'n_integer_units': self.options.n_integer_units,
        }
        value = cli_values[name]
        return self.config['cpu'][name] if value is None else value

    def _width(self, component):
        if self.options.superscalar_width is not None:
            return self.options.superscalar_width
        return self.config[component]['width']

    def _capacity(self, component):
        if self.options.capacity is not None:
            return self.options.capacity
        return self.config[component]['capacity']

    def _create_branch_predictor(self):
        if self.options.always_taken:
            return AlwaysTaken()
        if self.options.never_taken:
            return NeverTaken()
        if self.options.back_taken_forward_not:
            return BackTakenForwardNot()
        history_table = self.options.branch_history_table
        if history_table is not None:
            return BranchHistoryTable(n_entries=history_table[0],
                                      n_prediction_bits=history_table[1])
        predictor_config = self.config['cpu']['branch_predictor']
        predictor_type = predictor_config.get('type', 'bht')
        if predictor_type == 'gshare':
            return GShare(
                n_entries=predictor_config['n_entries'],
                n_prediction_bits=predictor_config['n_prediction_bits'],
                history_bits=predictor_config.get('history_bits', 8))
        if predictor_type == 'bht':
            return BranchHistoryTable(
                n_entries=predictor_config['n_entries'],
                n_prediction_bits=predictor_config['n_prediction_bits'])
        raise ValueError('unknown branch predictor type %r' % predictor_type)
