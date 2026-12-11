import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from concurrent_server import serve
from purepynet_server import create_listener
from purepynet_client import exchange_many
from protocol_utils import encode_frame, FrameReader


class ConcurrentTests(unittest.TestCase):
    def setUp(self):
        self.listener = create_listener('127.0.0.1', 0)
        self.host, self.port = self.listener.getsockname()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=serve, args=(self.listener, self.stop), kwargs={'workers': 2, 'timeout': 3})
        self.thread.start()

    def tearDown(self):
        self.stop.set()
        self.thread.join(5)
        self.listener.close()
        self.assertFalse(self.thread.is_alive())

    def connect(self):
        conn = socket.create_connection((self.host, self.port), timeout=2)
        self.addCleanup(conn.close)
        return conn

    def test_idle_client_does_not_block_other(self):
        conn = self.connect()
        conn.sendall(encode_frame('first'))
        self.assertEqual(FrameReader(conn).read_frame().message, 'first')
        self.assertEqual(exchange_many(['second'], self.host, self.port, timeout=1), ['second'])

    def test_many_clients(self):
        def call(i):
            messages = [str(i), 'again']
            return exchange_many(messages, self.host, self.port, timeout=2)
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(list(pool.map(call, range(12))), [[str(i), 'again'] for i in range(12)])

    def test_capacity_and_release(self):
        a, b = self.connect(), self.connect()
        for conn in (a, b):
            conn.sendall(encode_frame('hold'))
            self.assertEqual(FrameReader(conn).read_frame().message, 'hold')
        c = self.connect()
        c.sendall(encode_frame('queued'))
        c.settimeout(0.15)
        with self.assertRaises(socket.timeout):
            c.recv(1)
        a.close()
        c.settimeout(2)
        self.assertEqual(FrameReader(c).read_frame().message, 'queued')

    def test_shutdown_idle(self):
        conn = self.connect()
        conn.sendall(encode_frame('hold'))
        self.assertEqual(FrameReader(conn).read_frame().message, 'hold')
        self.stop.set()
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(conn.recv(1), b'')

    def test_invalid_limits(self):
        with self.assertRaises(ValueError):
            serve(self.listener, self.stop, workers=0)
