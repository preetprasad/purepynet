"""Deterministic per-document JSON budgets; no wall-clock or global state."""
from dataclasses import dataclass
import json
import math


@dataclass(frozen=True)
class ParserBudget:
    max_bytes: int = 4096
    max_depth: int = 16
    max_tokens: int = 2048
    max_number_chars: int = 128

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for v in vars(self).values()):
            raise ValueError('positive integer limits required')

    def loads(self, raw, *, encoding='utf-8', object_pairs_hook=None):
        if not isinstance(raw, bytes) or len(raw) > self.max_bytes:
            raise ValueError('JSON byte budget exceeded')
        text = raw.decode(encoding)
        depth = tokens = 0
        quoted = escaped = atom = False
        for c in text:
            if quoted:
                if escaped:
                    escaped = False
                elif c == '\\':
                    escaped = True
                elif c == '"':
                    quoted = False
                continue
            if c in ' \t\r\n':
                atom = False
                continue
            if c in '{}[],:"':
                atom = False
                tokens += 1
                if c == '"':
                    quoted = True
                elif c in '{[':
                    depth += 1
                    if depth > self.max_depth:
                        raise ValueError('JSON depth budget exceeded')
                elif c in '}]':
                    depth -= 1
                    if depth < 0:
                        raise ValueError('invalid JSON nesting')
            elif not atom:
                tokens += 1
                atom = True
            if tokens > self.max_tokens:
                raise ValueError('JSON token budget exceeded')
        def number(s, convert):
            if len(s) > self.max_number_chars:
                raise ValueError('JSON number budget exceeded')
            result = convert(s)
            if isinstance(result, float) and not math.isfinite(result):
                raise ValueError('nonfinite JSON number')
            return result
        def constant(s):
            raise ValueError('nonfinite JSON constant')
        try:
            return json.loads(text, object_pairs_hook=object_pairs_hook,
                              parse_int=lambda s: number(s, int),
                              parse_float=lambda s: number(s, float),
                              parse_constant=constant)
        except RecursionError as exc:
            raise ValueError('JSON nesting exceeded') from exc
