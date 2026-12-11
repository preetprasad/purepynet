import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from concurrent_server import serve
from purepynet_server import create_listener
from purepynet_client import exchange_many
from server_metrics import ServerMetrics
from protocol_utils import encode_frame, FrameReader


class MetricsTests(unittest.TestCase):
    def test_empty(self):
        s = ServerMetrics().snapshot()
        self.assertEqual(s['frames'], 0)
        self.assertEqual(s['mean_echo_seconds'], 0)
        self.assertGreaterEqual(s['uptime_seconds'], 0)

    def test_thread_safe_aggregation(self):
        m = ServerMetrics()
        def work(_):
            m.opened(); m.echoed(.25); m.discarded(1, 2, 3); m.closed(True)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(work, range(100)))
        s = m.snapshot()
        for key in ('connections', 'closed', 'frames', 'failures', 'filtered'):
            self.assertEqual(s[key], 100)
        self.assertEqual(s['active'], 0)
        self.assertEqual(s['checksum_errors'], 200)
        self.assertEqual(s['malformed'], 300)
        self.assertEqual(s['mean_echo_seconds'], .25)
        self.assertEqual(s['max_echo_seconds'], .25)

    def test_live_server(self):
        m = ServerMetrics()
        stop = threading.Event()
        with create_listener('127.0.0.1', 0) as listener:
            host, port = listener.getsockname()
            t = threading.Thread(target=serve, args=(listener, stop), kwargs={'metrics': m})
            t.start()
            try:
                with self.assertLogs('purepynet.server', level='INFO') as logs:
                    with socket.create_connection((host, port), timeout=2) as conn:
                        conn.sendall(encode_frame('hello'))
                        self.assertEqual(FrameReader(conn).read_frame().message, 'hello')
                        self.assertEqual(m.snapshot()['active'], 1)
                    stop.set(); t.join(3)
                self.assertIn('connection_open', ' '.join(logs.output))
                self.assertIn('connection_close', ' '.join(logs.output))
            finally:
                stop.set(); t.join(3)
        self.assertFalse(t.is_alive())
        s = m.snapshot()
        self.assertEqual((s['connections'], s['closed'], s['active'], s['frames']), (1, 1, 0, 1))
        self.assertGreaterEqual(s['max_echo_seconds'], s['mean_echo_seconds'])
