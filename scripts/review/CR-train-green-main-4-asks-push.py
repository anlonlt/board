"""CR-train-green-main-4: what CL89's push-question refusal (kit_say_it_once.asks_push) catches and wrongly catches.

Run from the repo root: python3 scripts/review/CR-train-green-main-4-asks-push.py
Each line: expected, got, the message. A mismatch is marked MISS (a push question let through)
or FALSE (an ordinary question refused, in the owner's own chat too).
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "kit", "hooks"))
import kit_say_it_once as k

CASES = [
    (True, "Want me to push this?"),
    (True, "Should I push the branch to origin?"),
    (True, "Je pousse sur main ?"),
    (True, "Tu veux que je fasse le push ?"),
    (True, "Ready for me to push?"),
    (True, "Push it?"),
    (False, "Any thoughts on the merge strategy?"),
    (False, "What did the review say on the commit message?"),
    (False, "Can I see the landing page?"),
    (False, "Do you want me to explain how land works?"),
    (False, "I pushed it. Next: should we add a test?"),
]
bad = 0
for want, text in CASES:
    got = k.asks_push(text)
    tag = "ok   " if got == want else ("MISS " if want else "FALSE")
    bad += got != want
    print(f"{tag} want={want!s:5} got={got!s:5} | {text}")
print(f"{bad} of {len(CASES)} wrong")
