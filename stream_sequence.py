"""32-bit serial arithmetic with explicit rejection of half-space ambiguity."""
MOD = 1 << 32
HALF = MOD // 2


def unwrap_sequence(wire, reference):
    """Return the absolute sequence nearest reference (RFC 1982-style)."""
    delta = (wire - reference) % MOD
    if delta == HALF:
        raise ValueError('ambiguous sequence')
    return reference + (delta if delta < HALF else delta - MOD)
