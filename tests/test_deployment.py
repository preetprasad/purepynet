import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'deployment/manage.sh'

class DeploymentTests(unittest.TestCase):
    def test_dispatch_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ('systemctl', 'journalctl', 'logrotate'):
                p = Path(directory) / name
                p.write_text('#!/bin/sh\nprintf "%s\\n" "${0##*/}" "$@"\nexit 7\n')
                p.chmod(0o755)
            env = dict(os.environ, PATH=directory + ':' + os.environ['PATH'])
            for action in ('start', 'stop', 'restart', 'status', 'logs', 'rotate'):
                with self.subTest(action=action):
                    result = subprocess.run([str(SCRIPT), action], env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 7)
                    expected = (['journalctl', '-u', 'purepynet.service', '-n', '100', '--no-pager'] if action == 'logs' else ['logrotate', '/etc/logrotate.d/purepynet'] if action == 'rotate' else ['systemctl', action, 'purepynet.service'])
                    self.assertEqual(result.stdout.splitlines(), expected)
            for args in ([], ['unknown'], ['start', 'other.service']):
                result = subprocess.run([str(SCRIPT), *args], env=env, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')

    def test_file_logging_configuration(self):
        from server_config import load_config
        config = load_config(ROOT / 'deployment/server.file-log.json')
        self.assertEqual(config['log_file'], '/var/log/purepynet/server.log')
        self.assertIn('LogsDirectory=purepynet', (ROOT / 'purepynet.service').read_text())
        self.assertIn(config['log_file'], (ROOT / 'deployment/purepynet.logrotate').read_text())
