import tempfile
from pathlib import Path

from rv_asm import assemble_file
from procsim.cli.args import get_args
from procsim.cli.report import print_report
from procsim.config import load_config
from procsim.core.end_of_program import EndOfProgram
from procsim.core.logging import configure_logging, get_logger
from procsim.cpu.processor import ProcessorOptions
from procsim.program import load_elf, save_instructions
from procsim.soc import SoC

log = get_logger('simulation')


def main():
    args = get_args()
    configure_logging(args.debug)
    config = load_config(args.config)
    source = Path(args.PROGRAM)
    temp_dir = None

    try:
        if source.suffix.lower() == '.s':
            temp_dir = tempfile.TemporaryDirectory(prefix='procsim-')
            elf_path = Path(temp_dir.name) / (source.stem + '.elf')
            assemble_file(source, elf_path)
            program_path = elf_path
            instruction_file = str(source) + '.disasm'
        else:
            program_path = source
            instruction_file = args.PROGRAM + '.disasm'

        program = load_elf(program_path)
        n_instructions = save_instructions(program, instruction_file)

        log.debug('simulation.start',
                  program=args.PROGRAM,
                  elf=str(program_path),
                  entry='0x%08x' % program.entry,
                  instructions=n_instructions,
                  instruction_file=instruction_file,
                  config=args.config or 'configs/default')

        options = ProcessorOptions(
            superscalar_width=args.superscalar_width,
            capacity=args.capacity,
            n_branch_units=args.n_branch_units,
            n_integer_units=args.n_integer_units,
            branch_history_table=args.branch_history_table,
            always_taken=args.always_taken,
            never_taken=args.never_taken,
            back_taken_forward_not=args.back_taken_forward_not,
            data_forwarding=args.no_forwarding,
            bypassing=args.no_bypassing,
            isa=args.isa,
        )
        soc = SoC(program, config, options)

        try:
            _run(soc, args)
        except EndOfProgram:
            if args.console_output:
                print('end:\t' + soc.console_output())
            print_report(soc, config, log)
            soc.finalize()
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


def _run(soc, args):
    clock = soc.clock
    processor = soc.processor
    reorder_buffer = processor.reorder_buffer

    if args.plot:
        import matplotlib.pyplot as plt

        cycles = []
        ins_per_cycle = []
        bpr = []
        plt.ion()

        ax1 = plt.subplot(211)
        ax1.set_ylim(0, processor.superscalar_width)
        ax1.set_ylabel('Instructions/Cycle')
        ax1.set_xlim(0, 1)
        ax1.set_xlabel('CPU Cycle')
        ax1.set_title('Average Instruction Throughput')
        graph1 = ax1.plot(cycles, ins_per_cycle)[0]

        ax2 = plt.subplot(212)
        ax2.set_ylim(0, 1.0)
        ax2.set_ylabel('Branch Prediction Accuracy')
        ax2.set_xlim(0, 1)
        ax2.set_xlabel('CPU Cycle')
        ax2.set_title('Average Branch Prediction Accuracy')
        graph2 = ax2.plot(cycles, bpr)[0]

    while True:
        out = str(clock.n_ticks) + ':\t' + soc.console_output()

        if args.step_execution:
            if args.console_output:
                out = ''
            input(out)
        elif args.console_output:
            print(out)

        # Update graph.
        if args.plot:
            cycles.append(clock.n_ticks)
            ins_per_cycle.append(reorder_buffer.n_committed / max(1, clock.n_ticks))
            bpr.append(max(1, reorder_buffer.n_branch_correct)
                       / max(1, (reorder_buffer.n_branch_correct
                                 + reorder_buffer.n_branch_incorrect)))

            ax1.set_xlim(0, clock.n_ticks + 2)
            graph1.set_data(cycles, ins_per_cycle)

            ax2.set_xlim(0, clock.n_ticks + 2)
            graph2.set_data(cycles, bpr)

            plt.draw()
            plt.pause(0.01)

        soc.tick()
