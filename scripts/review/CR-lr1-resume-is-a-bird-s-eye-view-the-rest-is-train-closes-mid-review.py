"""CR-LR1 own case: a train whose only step is complete but under review (review_started, no verdict yet)."""
import importlib.util, sys
spec = importlib.util.spec_from_file_location("k", sys.argv[1]); k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
m = k.mirror_dir(k.argparse.Namespace(mirror=None))
posts, _ = k._load_board_docs(m)
p = posts["lr1-resume-is-a-bird-s-eye-view-the-rest-is"]
print("LR1 status:", p.get("status"), "| review_started:", p.get("review_started"), "| reviewed:", p.get("reviewed"))
print("review_due:", k.review_due(p))
calls = []
got = k.trains_autoclose(dict(posts), now="2026-12-04T09:00:00Z", write=lambda d, r: calls.append(d) or True)
print("would close now (dry writer):", [(t, why) for t, why, _ in got])
# then the review says redirect: the step reopens
posts2 = dict(posts); posts2["_train-lean-resume"] = dict(posts2.get("_train-lean-resume") or {}, status="closed")
posts2["lr1-resume-is-a-bird-s-eye-view-the-rest-is"] = dict(p, status="redirect")
print("train_check after redirect on the closed train:", repr(k.train_check(posts2, "lean-resume"))[:300])
print("size reason:", repr(k.train_size_reason(posts2, "lean-resume")), "| close reason:", repr(k.train_close_reason(posts2, "lean-resume")))
