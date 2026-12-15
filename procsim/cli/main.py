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
        trace_file = str(source) + '.trace.csv'

        try:
            _run(soc, args, trace_file)
        except EndOfProgram:
            if args.console_output:
                print('end:\t' + soc.console_output())
            print_report(soc, config, log)
            print('Performance Trace: %s' % trace_file)
            if args.plot_gif:
                print('Performance GIF: %s' % args.plot_gif)
            soc.finalize()
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


def _run(soc, args, trace_file):
    clock = soc.clock
    from procsim.core.tracing.trace import PerformanceTracer
    tracer = PerformanceTracer(soc)
    clock.register(tracer)
    plot = None
    if args.plot or args.plot_gif:
        from procsim.cli.live_plot import LivePlot
        plot = LivePlot(soc, tracer, gif_path=args.plot_gif,
                        interactive=args.plot)

    try:
        while True:
            out = str(clock.n_ticks) + ':\t' + soc.console_output()

            if args.step_execution:
                if args.console_output:
                    out = ''
                input(out)
            elif args.console_output:
                print(out)

            soc.tick()

            if plot is not None:
                plot.update()
    finally:
        tracer.write_csv(trace_file)
        if plot is not None:
            plot.close()
