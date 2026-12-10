"""P5.1c breaks: one planted fault per intent case (I1 seal, I2 key hash, I3 trial copy, I4 the bar and the session
record, I5 contamination); `done` runs it in a throwaway copy and tests/test_carte_ab.py must then fail."""
p = "scripts/carte_ab.py"
s = open(p).read()
R = [('    if not seal:\n        raise Refused("empty seal")', '    return True\n    if not seal:\n        raise Refused("empty seal")'),
     ('    if sha != pl["key_sha256"]:\n        raise Refused("the key changed', '    if False:\n        raise Refused("the key changed'),
     ('    if arm == "nocarte":\n        _remove(os.path.join(work, NOTES_REL))', '    if arm == "nocarte":\n        pass'),
     ('BAR = 0.5', 'BAR = 0.3'),
     ('out["tool_calls"] += 1', 'out["tool_calls"] += 0'),
     ('    rx = FORBID.get(arm)\n    return any(', '    rx = FORBID.get(arm)\n    return False and any(')]
for a, b in R:
    assert a in s, a
    s = s.replace(a, b, 1)
open(p, "w").write(s)
