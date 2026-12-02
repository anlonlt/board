"""MAP2 breaks: one planted fault per intent case (I1 seal, I2 key hash, I3 tie, I4 session record, I5 contamination); `done` runs it in a throwaway copy and the check must then fail."""
p="scripts/map_ab.py"; s=open(p).read()
R=[('    if not seal:\n        raise Refused("empty seal")','    return True\n    if not seal:\n        raise Refused("empty seal")'),
   ('    if sha != pl["key_sha256"]:\n        raise Refused("the key changed after the plan was drawn (%s, plan says %s): grading refused"','    if False:\n        raise Refused("the key changed after the plan was drawn (%s, plan says %s): grading refused"'),
   ('abs(ta - tb) / max(ta, tb) >= 0.10:','abs(ta - tb) / max(ta, tb) >= 0.0:'),
   ('out["tool_calls"] += 1','out["tool_calls"] += 0'),
   ('    rx = FORBID.get(arm, FORBID["carte"])','    return False\n    rx = FORBID.get(arm, FORBID["carte"])')]
for a,b in R:
    assert a in s, a
    s=s.replace(a,b,1)
open(p,"w").write(s)
