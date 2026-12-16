import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import structlog
from structlog.testing import capture_logs

from procsim.core.clock import Clock
from procsim.core.clocked import Clocked
from procsim.core.logging import configure_logging, get_logger
from procsim.cpu.register_file import RegisterFile
from procsim.cli.args import get_args


class TestLogging(unittest.TestCase):

    def tearDown(self):
        configure_logging()
        structlog.contextvars.clear_contextvars()

    def test_debug_disabled_by_default(self):
        output = io.StringIO()
        with redirect_stderr(output):
            configure_logging()
            get_logger('test').debug('hidden_event', value=1)
        self.assertEqual(output.getvalue(), '')

    def test_debug_enabled_emits_structured_event(self):
        output = io.StringIO()
        with redirect_stderr(output):
            configure_logging(debug=True)
            get_logger('test').debug('pipeline_event', tag='ROB7', value=42)
        rendered = output.getvalue()
        self.assertIn('pipeline_event', rendered)
        self.assertIn('component=test', rendered)
        self.assertIn('tag=ROB7', rendered)
        self.assertIn('value=42', rendered)

    def test_clock_binds_cycle_context(self):
        output = io.StringIO()
        clock = Clock()
        component = LoggingComponent()
        clock.register(component)

        with redirect_stderr(output):
            configure_logging(debug=True)
            clock.tick()

        rendered = output.getvalue()
        self.assertIn('clock_component_event', rendered)
        self.assertIn('cpu_cycle=0', rendered)
        self.assertIn('time_fs=0', rendered)

    def test_register_file_events_are_structured(self):
        register_file = RegisterFile(2, n_banks=1, read_ports=1)
        configure_logging(debug=True)
        with capture_logs() as logs:
            self.assertEqual(register_file.request_read(('r0',)), {'r0': 0})
            self.assertIsNone(register_file.request_read(('r1',)))

        self.assertEqual([entry['event'] for entry in logs],
                         ['register_file.read', 'register_file.read_denied'])
        self.assertEqual(logs[0]['component'], 'register_file')
        self.assertEqual(logs[0]['registers'], ('r0',))
        self.assertEqual(logs[1]['requirements'], (1,))

    @patch('sys.argv', ['procsim', 'programs/fib.elf', '--debug'])
    def test_debug_argument(self):
        self.assertTrue(get_args().debug)


class LoggingComponent(Clocked):

    def operate(self):
        get_logger('test').debug('clock_component_event')

    def trigger(self):
        pass
