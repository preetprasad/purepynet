"""Local interactive administration for the concurrent echo server."""
import cmd
import json
import logging
import socket
import threading
from collections import deque


class AdminState(logging.Handler):
    def __init__(self, metrics):
        super().__init__()
        self.metrics = metrics
        self._guard = threading.Lock()
        self._clients = {}
        self._next = 0
        self._logs = deque(maxlen=100)

    def add(self, conn, address):
        with self._guard:
            self._next += 1
            self._clients[self._next] = (conn, address)
            return self._next

    def remove(self, ident):
        with self._guard:
            self._clients.pop(ident, None)

    def clients(self):
        with self._guard:
            return [{'id': i, 'address': list(a)} for i, (_, a) in self._clients.items()]

    def kick(self, ident):
        with self._guard:
            entry = self._clients.get(ident)
            if entry is None:
                return False
            try:
                entry[0].shutdown(socket.SHUT_RDWR)
            except OSError:
                return False
            return True

    def emit(self, record):
        with self._guard:
            self._logs.append(self.format(record)[:2048])

    def logs(self):
        with self._guard:
            return list(self._logs)


class Console(cmd.Cmd):
    prompt = 'purepynet> '

    def __init__(self, state, stop, **kwargs):
        super().__init__(**kwargs)
        self.state, self.stop = state, stop

    def output(self, value):
        print(json.dumps(value), file=self.stdout, flush=True)

    def do_clients(self, arg):
        """clients: list admitted connections."""
        self.output(self.state.clients())

    def do_stats(self, arg):
        """stats: display current aggregate metrics."""
        self.output(self.state.metrics.snapshot())

    def do_logs(self, arg):
        """logs: display up to 100 recent server log records."""
        self.output(self.state.logs())

    def do_kick(self, arg):
        """kick ID: disconnect one admitted client."""
        try:
            ident = int(arg)
        except ValueError:
            self.output({'error': 'expected integer client ID'})
            return
        self.output({'kicked': self.state.kick(ident)})

    def do_quit(self, arg):
        """quit: request orderly server shutdown."""
        self.stop.set()
        return True

    do_EOF = do_quit

    def emptyline(self):
        pass


if __name__ == '__main__':
    from concurrent_server import main
    import sys
    raise SystemExit(main(['--admin-console', *sys.argv[1:]]))
