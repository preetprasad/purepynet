"""Opt-in, blocking TLS/TCP packet boundary using the standard library."""
import ipaddress
import socket
import ssl
import struct


def client_context(cafile=None):
    context = ssl.create_default_context(cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def server_context(certfile, keyfile):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile, keyfile)
    return context


class TLSCarrier:
    """Length-prefixed packets over a verified TLS connection; single owner."""
    def __init__(self, sock, max_packet=65535):
        if not isinstance(sock, ssl.SSLSocket) or sock.version() is None:
            raise ValueError('established TLS socket required')
        if type(max_packet) is not int or not 1 <= max_packet <= 1048576:
            raise ValueError('invalid packet limit')
        self.socket = sock
        self.max_packet = max_packet
        self.closed = False

    @classmethod
    def connect(cls, address, hostname, *, cafile=None, timeout=5, max_packet=65535):
        if not hostname or not ipaddress.ip_address(address[0]).is_loopback:
            raise ValueError('hostname and numeric loopback address required')
        context = client_context(cafile)
        raw = socket.create_connection(address, timeout=timeout)
        try:
            tls = context.wrap_socket(raw, server_hostname=hostname, suppress_ragged_eofs=False)
            try:
                return cls(tls, max_packet)
            except BaseException:
                tls.close()
                raise
        except BaseException:
            raw.close()
            raise

    @classmethod
    def accept(cls, listener, context, *, timeout=5, max_packet=65535):
        if not ipaddress.ip_address(listener.getsockname()[0]).is_loopback:
            raise ValueError('loopback listener required')
        if context.protocol != ssl.PROTOCOL_TLS_SERVER or context.minimum_version < ssl.TLSVersion.TLSv1_2:
            raise ValueError('TLS server context required')
        raw, _ = listener.accept()
        try:
            raw.settimeout(timeout)
            tls = context.wrap_socket(raw, server_side=True, suppress_ragged_eofs=False)
            try:
                return cls(tls, max_packet)
            except BaseException:
                tls.close()
                raise
        except BaseException:
            raw.close()
            raise

    def transmit(self, packet):
        if self.closed:
            raise RuntimeError('carrier closed')
        if not isinstance(packet, bytes) or not 1 <= len(packet) <= self.max_packet:
            raise ValueError('invalid packet size')
        try:
            self.socket.sendall(struct.pack('!I', len(packet)) + packet)
        except OSError:
            self.close()
            raise

    def _exact(self, count):
        result = bytearray()
        while len(result) < count:
            chunk = self.socket.recv(count - len(result))
            if not chunk:
                raise EOFError('TLS packet stream ended')
            result.extend(chunk)
        return bytes(result)

    def receive(self):
        if self.closed:
            raise RuntimeError('carrier closed')
        try:
            size, = struct.unpack('!I', self._exact(4))
            if not 1 <= size <= self.max_packet:
                raise ValueError('invalid incoming packet size')
            return self._exact(size)
        except (OSError, EOFError, ValueError):
            self.close()
            raise

    def close(self):
        self.closed = True
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
