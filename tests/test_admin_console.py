import io
import logging
import socket
import threading
import unittest
from admin_console import AdminState, Console
from concurrent_server import serve
from purepynet_server import create_listener
from server_metrics import ServerMetrics
from protocol_utils import encode_frame, FrameReader


class AdminTests(unittest.TestCase):
    def test_live_kick_and_isolation(self):
        metrics = ServerMetrics()
        state = AdminState(metrics)
        stop = threading.Event()
        with create_listener('127.0.0.1', 0) as listener:
            worker = threading.Thread(target=serve, args=(listener, stop), kwargs=dict(metrics=metrics, admin=state))
            worker.start()
            try:
                with socket.create_connection(listener.getsockname(), timeout=2) as a, socket.create_connection(listener.getsockname(), timeout=2) as b:
                    for conn in (a, b):
                        conn.sendall(encode_frame('hello'))
                        self.assertEqual(FrameReader(conn).read_frame().message, 'hello')
                    ident = next(c['id'] for c in state.clients() if c['address'][1] == a.getsockname()[1])
                    self.assertTrue(state.kick(ident))
                    self.assertEqual(a.recv(1), b'')
                    b.sendall(encode_frame('still here'))
                    self.assertEqual(FrameReader(b).read_frame().message, 'still here')
            finally:
                stop.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())
            self.assertEqual(state.clients(), [])

    def test_commands_and_bounded_logs(self):
        state = AdminState(ServerMetrics())
        for i in range(110):
            state.emit(logging.LogRecord('test', 20, '', 0, str(i), (), None))
        self.assertEqual(len(state.logs()), 100)
        self.assertEqual(state.logs()[0], '10')
        out = io.StringIO()
        stop = threading.Event()
        console = Console(state, stop, stdout=out)
        for command in ('clients', 'stats', 'logs', 'kick x', 'kick 999'):
            console.onecmd(command)
        self.assertIn('"kicked": false', out.getvalue())
        self.assertIn('expected integer', out.getvalue())
        self.assertTrue(console.onecmd('quit'))
        self.assertTrue(stop.is_set())
