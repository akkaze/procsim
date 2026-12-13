import argparse

def get_args():
    """Return an argparse Namespace containing program arguments."""
    DESCRIPTION = 'Superscalar out-of-order processor simulator.'

    parser = argparse.ArgumentParser(prog='procsim',
                                     description=DESCRIPTION)
    parser.add_argument('PROGRAM',
                        help='RV32IM/RV32F/RVV ELF executable, or .S source to '
                             'assemble into a temporary ELF before simulation')
    parser.add_argument('--config', help='configuration set directory (default: configs/default)')
    parser.add_argument('--isa',
                        help='enabled extension groups, e.g. rv32imfv '
                             '(default: cpu/cpu.yaml)')

    branch_predictors = parser.add_mutually_exclusive_group()
    branch_predictors.add_argument('--branch-history-table',
                                   nargs=2,
                                   default=None,
                                   type=int,
                                   dest='branch_history_table',
                                   metavar=('N_ENTRIES', 'N_PREDICTION_BITS'))
    branch_predictors.add_argument('--always-taken',
                                   action='store_true',
                                   dest='always_taken')
    branch_predictors.add_argument('--never-taken',
                                   action='store_true',
                                   dest='never_taken')
    branch_predictors.add_argument('--back-taken-forward-not',
                                   action='store_true',
                                   dest='back_taken_forward_not')

    parser.add_argument('--n-integer-units',
                        action='store',
                        default=None,
                        type=int,
                        dest='n_integer_units')

    parser.add_argument('--n-branch-units',
                        action='store',
                        default=None,
                        type=int,
                        dest='n_branch_units')

    parser.add_argument('--superscalar-width',
                        action='store',
                        default=None,
                        type=int,
                        dest='superscalar_width')

    parser.add_argument('--capacity',
                        action='store',
                        default=None,
                        type=int,
                        dest='capacity')

    parser.add_argument('--no-bypassing',
                        action='store_false',
                        dest='no_bypassing')

    parser.add_argument('--no-forwarding',
                        action='store_false',
                        dest='no_forwarding')

    parser.add_argument('--step-execution',
                        action='store_true',
                        dest='step_execution')

    parser.add_argument('--plot',
                        action='store_true',
                        dest='plot',
                        help='Show a live six-panel performance dashboard '
                             '(throughput, front-end supply, ROB occupancy, '
                             'branch accuracy, cache hit rate, bottlenecks)')

    parser.add_argument('--plot-gif',
                        metavar='PATH',
                        dest='plot_gif',
                        default=None,
                        help='Record the dashboard and save it as an animated '
                             'GIF at PATH (implies --plot sampling; works '
                             'headless with MPLBACKEND=Agg)')

    parser.add_argument('--no-console-output',
                        action='store_false',
                        dest='console_output')

    parser.add_argument('--debug',
                        action='store_true',
                        help='enable structured pipeline debug logs on stderr')

    return parser.parse_args()
