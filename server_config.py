"""Validated JSON configuration for the concurrent server."""
import json
from parser_budget import ParserBudget
import math
from pathlib import Path
from protocol_utils import parse_mac


def load_config(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate configuration key: ' + key)
            result[key] = value
        return result
    with Path(path).open('rb') as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError('configuration too large')
    data = ParserBudget(max_bytes=65536, max_tokens=32768).loads(raw, object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError('configuration must be an object')
    validators = {
        'host': lambda v: isinstance(v, str) and bool(v) and '\x00' not in v,
        'port': lambda v: type(v) is int and 0 <= v <= 65535,
        'workers': lambda v: type(v) is int and 1 <= v <= 256,
        'timeout': lambda v: type(v) in (int, float) and 0 < v < math.inf,
        'mac': lambda v: isinstance(v, str),
        'log_level': lambda v: v in ('DEBUG', 'INFO', 'WARNING', 'ERROR'),
        'log_file': lambda v: v is None or isinstance(v, str) and bool(v) and '\x00' not in v,
        'metrics': lambda v: type(v) is bool,
    }
    for key, value in data.items():
        if key not in validators or not validators[key](value):
            raise ValueError('invalid configuration field: ' + key)
    if 'mac' in data:
        data['mac'] = parse_mac(data['mac'])
    return data
