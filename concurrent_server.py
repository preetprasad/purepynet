"""Tier 7.1: bounded threaded server for the existing framed echo protocol."""
import argparse
import json
import logging
from server_metrics import ServerMetrics, LOGGER
import socket
import threading
from purepynet_server import create_listener, handle_connection
from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, DEFAULT_SERVER_MAC, parse_mac


def serve(listener, stop, *, workers=8, timeout=DEFAULT_TIMEOUT, server_mac=DEFAULT_SERVER_MAC, metrics=None):
    """Own accepted sockets until shutdown; caller owns listener and stop event."""
    if type(workers) is not int or not 1 <= workers <= 256 or not 0 < timeout < float('inf'):
        raise ValueError('invalid worker count or timeout')
    slots = threading.BoundedSemaphore(workers)
    lock = threading.Lock()
    active = {}
    previous = listener.gettimeout()
    listener.settimeout(0.1)

    def run(conn):
        failed = False
        if metrics is not None:
            metrics.opened()
        LOGGER.info('connection_open')
        try:
            with conn:
                handle_connection(conn, timeout, server_mac=server_mac, metrics=metrics)
        except (OSError, ValueError) as exc:
            failed = True
            LOGGER.warning("connection_error type=%s", type(exc).__name__)
        finally:
            if metrics is not None:
                metrics.closed(failed)
            LOGGER.info('connection_close failed=%s', failed)
            with lock:
                active.pop(threading.current_thread(), None)
                slots.release()

    try:
        while not stop.is_set():
            if not slots.acquire(timeout=0.1):
                continue
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                slots.release()
                continue
            except BaseException:
                slots.release()
                raise
            if stop.is_set():
                conn.close()
                slots.release()
                break
            thread = threading.Thread(target=run, args=(conn,))
            with lock:
                active[thread] = conn
                try:
                    thread.start()
                except BaseException:
                    del active[thread]
                    conn.close()
                    slots.release()
                    raise
    finally:
        with lock:
            pending = list(active.items())
            for _, conn in pending:
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
        for thread, _ in pending:
            thread.join()
        listener.settimeout(previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument('--mac', type=parse_mac, default=DEFAULT_SERVER_MAC)
    parser.add_argument('--log-level', choices=('DEBUG', 'INFO', 'WARNING', 'ERROR'), default='ERROR')
    parser.add_argument('--log-file')
    parser.add_argument('--metrics', action='store_true', help='print final JSON metrics on shutdown')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535 or not 1 <= args.workers <= 256 or not 0 < args.timeout < float('inf'):
        parser.error('invalid port, workers or timeout')
    logging.basicConfig(level=getattr(logging, args.log_level), filename=args.log_file,
                        format='%(asctime)s %(levelname)s %(message)s')
    metrics = ServerMetrics() if args.metrics else None
    stop = threading.Event()
    try:
        with create_listener(args.host, args.port) as listener:
            print('Listening on %s:%s' % listener.getsockname(), flush=True)
            serve(listener, stop, workers=args.workers, timeout=args.timeout, server_mac=args.mac, metrics=metrics)
    except KeyboardInterrupt:
        return 0
    finally:
        if args.metrics:
            print(json.dumps(metrics.snapshot(), sort_keys=True), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
