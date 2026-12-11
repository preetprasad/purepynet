import json
import pathlib
import signal
import subprocess
import sys
import tempfile
import unittest
from server_config import load_config


class ConfigTests(unittest.TestCase):
    def test_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'config.json'
            p.write_text('{"workers": 4, "metrics": true}')
            self.assertEqual(load_config(p), {'workers': 4, 'metrics': True})
            for raw in ('[]', '{"workers":true}', '{"port":65536}', '{"timeout":NaN}', '{"x":1}', '{"port":1,"port":2}', '{"mac":"bad"}'):
                p.write_text(raw)
                with self.assertRaises(ValueError):
                    load_config(p)

    def test_cli_override_and_signal_shutdown(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / 'config.json'
            p.write_text(json.dumps({'port': 5000, 'metrics': True}))
            proc = subprocess.Popen([sys.executable, 'concurrent_server.py', '--config', str(p), '--port', '0'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                import select
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                line = proc.stdout.readline()
                self.assertTrue(line.startswith('Listening on 127.0.0.1:'), line)
                self.assertNotEqual(int(line.strip().split(':')[-1]), 5000)
                proc.send_signal(signal.SIGTERM)
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 0, err)
                self.assertEqual(json.loads(out)['active'], 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.communicate()
