"""CR-LR1 recheck: bytes of kit.resume() (the train part) on the board's git copy origin/board-mirror, no board write."""
import importlib.util, sys, subprocess, tempfile, os
from unittest import mock
spec = importlib.util.spec_from_file_location("k", sys.argv[1]); k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
d = tempfile.mkdtemp(); r = subprocess.run(["git", "archive", "origin/board-mirror"], capture_output=True)
subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
posts, _ = k._load_board_docs(d)
with mock.patch.object(k, "_board_write", side_effect=AssertionError("no write")):
    out = k.resume(d, alive=set())
print("resume() bytes:", len(out.encode()), "chars:", len(out))
for t in ("agy","canary","demo","platforms","release","lean-resume"):
    st = k.train_steps(posts, t); rec = k.train_record(posts, t) or {}
    mid = [i for i, q in st if q.get("review_started") and not q.get("reviewed")]
    print(t, rec.get("status"), len(st), "steps; mid-review:", mid)
