"""Tier 7.1: bounded threaded server for the existing framed echo protocol."""
import argparse
import json
import logging
from server_metrics import ServerMetrics, LOGGER
import socket
import signal
from server_config import load_config
import threading
from purepynet_server import create_listener, handle_connection
from protocol_utils import DEFAULT_HOST, DEFAULT_PORT, DEFAULT_TIMEOUT, DEFAULT_SERVER_MAC, parse_mac


def serve(listener, stop, *, workers=8, timeout=DEFAULT_TIMEOUT, server_mac=DEFAULT_SERVER_MAC, metrics=None, admin=None):
    """Own accepted sockets until shutdown; caller owns listener and stop event."""
    if type(workers) is not int or not 1 <= workers <= 256 or not 0 < timeout < float('inf'):
        raise ValueError('invalid worker count or timeout')
    slots = threading.BoundedSemaphore(workers)
    lock = threading.Lock()
    active = {}
    previous = listener.gettimeout()
    listener.settimeout(0.1)

    def run(conn, address):
        ident = admin.add(conn, address) if admin is not None else None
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
            if admin is not None:
                admin.remove(ident)
            with lock:
                active.pop(threading.current_thread(), None)
                slots.release()

    try:
        while not stop.is_set():
            if not slots.acquire(timeout=0.1):
                continue
            try:
                conn, address = listener.accept()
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
            thread = threading.Thread(target=run, args=(conn, address))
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
    parser.add_argument('--config', help='JSON configuration file')
    parser.add_argument('--host', default=DEFAULT_HOST)
    parser.add_argument('--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument('--mac', type=parse_mac, default=DEFAULT_SERVER_MAC)
    parser.add_argument('--log-level', choices=('DEBUG', 'INFO', 'WARNING', 'ERROR'), default='ERROR')
    parser.add_argument('--log-file')
    parser.add_argument('--admin-console', action='store_true', help='enable local stdin administration')
    parser.add_argument('--metrics', action='store_true', help='print final JSON metrics on shutdown')
    preliminary, _ = parser.parse_known_args(argv)
    if preliminary.config:
        try:
            parser.set_defaults(**load_config(preliminary.config))
        except (OSError, ValueError, TypeError, argparse.ArgumentTypeError) as exc:
            parser.error(str(exc))
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535 or not 1 <= args.workers <= 256 or not 0 < args.timeout < float('inf'):
        parser.error('invalid port, workers or timeout')
    logging.basicConfig(level=getattr(logging, args.log_level), filename=args.log_file,
                        format='%(asctime)s %(levelname)s %(message)s')
    metrics = ServerMetrics() if args.metrics or args.admin_console else None
    stop = threading.Event()
    admin = None
    if args.admin_console:
        from admin_console import AdminState, Console
        admin = AdminState(metrics)
        LOGGER.addHandler(admin)
        old_level = LOGGER.level
        LOGGER.setLevel(logging.INFO)
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, lambda *_: stop.set())
    try:
        with create_listener(args.host, args.port) as listener:
            print('Listening on %s:%s' % listener.getsockname(), flush=True)
            if admin is not None:
                threading.Thread(target=Console(admin, stop).cmdloop, daemon=True).start()
            serve(listener, stop, workers=args.workers, timeout=args.timeout, server_mac=args.mac, metrics=metrics, admin=admin)
    except KeyboardInterrupt:
        return 0
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        if admin is not None:
            LOGGER.removeHandler(admin)
            LOGGER.setLevel(old_level)
        if args.metrics:
            print(json.dumps(metrics.snapshot(), sort_keys=True), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
