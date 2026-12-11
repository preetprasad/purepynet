"""Tier 6.1: bounded binary-safe in-memory file transfer over dialogues."""
import re

MAX_FRAME = 4096
MAX_FILE = 4000
MAX_FILES = 64
_NAME = re.compile(rb'[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z')


def _name(value):
    if not isinstance(value, bytes) or not _NAME.fullmatch(value):
        raise ValueError('invalid flat filename')
    return value


def request(command, name=None, data=b''):
    if command == 'LIST' and name is None and data == b'':
        return b'LIST'
    if command not in ('GET', 'PUT'):
        raise ValueError('invalid command')
    name = _name(name)
    if not isinstance(data, bytes) or len(data) > MAX_FILE or (command == 'GET' and data):
        raise ValueError('invalid file data')
    return command.encode('ascii') + b' ' + name + (b'\n' + data if command == 'PUT' else b'')


def response(wire):
    if not isinstance(wire, bytes) or not 1 <= len(wire) <= MAX_FRAME:
        raise ValueError('invalid response')
    if wire[:1] == b'\x00':
        return wire[1:]
    if wire[:1] == b'\x01':
        raise ValueError(wire[1:].decode('ascii'))
    raise ValueError('invalid status')


class FileService:
    def __init__(self):
        self._files = {}

    def handle(self, context, wire):
        try:
            if not isinstance(wire, bytes) or len(wire) > MAX_FRAME:
                raise ValueError('invalid request')
            if wire == b'LIST':
                return b'\x00' + b'\n'.join(sorted(self._files))
            if wire.startswith(b'GET '):
                name = _name(wire[4:])
                if name not in self._files:
                    raise ValueError('not found')
                return b'\x00' + self._files[name]
            if wire.startswith(b'PUT '):
                name, sep, data = wire[4:].partition(b'\n')
                _name(name)
                if not sep or len(data) > MAX_FILE:
                    raise ValueError('invalid file data')
                if name not in self._files and len(self._files) >= MAX_FILES:
                    raise ValueError('storage full')
                # LIST must always fit in one dialogue payload.
                if len(b'\n'.join(sorted(set(self._files) | {name}))) >= MAX_FRAME:
                    raise ValueError('listing full')
                self._files[name] = data
                return b'\x00'
            raise ValueError('invalid command')
        except ValueError as exc:
            return b'\x01' + str(exc).encode('ascii')


if __name__ == '__main__':
    service = FileService()
    data = bytes(range(256))
    response(service.handle(None, request('PUT', b'demo.bin', data)))
    assert response(service.handle(None, request('GET', b'demo.bin'))) == data
    print(response(service.handle(None, request('LIST'))).decode('ascii'))
    print('256 bytes; round trip OK')
