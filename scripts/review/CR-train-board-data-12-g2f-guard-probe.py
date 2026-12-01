"""Cross review of train board-data (G2F-CL72): feed the guard hook, as a real hook process, hand-written ArtifactData
writes on a real step post of the local board copy, and print which pass. Usage: python3 -I this.py <repo root of the
branch under test> <board.db to use>. It copies the board.db into a temp root, never touches the real one."""
import json, os, shutil, subprocess, sys, tempfile

wt, db = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
root = tempfile.mkdtemp(prefix="cr-g2f-")
shutil.copytree(os.path.join(wt, ".kit"), os.path.join(root, ".kit"), dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("board_data", "run"))
os.makedirs(os.path.join(root, ".kit", "board_data"))
shutil.copy(db, os.path.join(root, ".kit", "board_data", "board.db"))
hook = os.path.join(wt, "kit", "hooks", "kit_orchestrator_guard.py")
URL, C, POST = "https://claude.ai/artifact/x", "repos/board/posts", "cl11-one-board-token-per-machine-kept-across"
out = os.path.join(root, ".kit", "run", "artifact", "out", "posts")
os.makedirs(out)
kitfile = os.path.join(out, POST + ".json")
json.dump({"status": "complete", "column": "done"}, open(kitfile, "w"))
hand = os.path.join(root, "hand.json")
json.dump({"status": "complete", "column": "done"}, open(hand, "w"))


def run(ti, sub=False, role=""):
    d = {"tool_name": "ArtifactData", "tool_input": dict(ti, url=URL), "cwd": root, "session_id": "s-review"}
    if sub:
        d["agent_id"] = "a1"
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root, KIT_ROLE=role)
    p = subprocess.run([sys.executable, "-I", hook], input=json.dumps(d), capture_output=True, text=True, env=env, cwd=root)
    return "REFUSED" if p.returncode == 2 else "passes"


upd = lambda data, **k: dict({"action": "update", "collection": C, "doc_id": POST, "data": data}, **k)
CASES = [
    ("I1 update status complete + Done lane, part", "REFUSED", upd({"status": "complete", "column": "done"}), {}),
    ("I1 same, role orchestrator", "REFUSED", upd({"status": "complete"}), {"role": "orchestrator"}),
    ("I1 same, owner role", "passes", upd({"status": "complete"}), {"role": "owner"}),
    ("I2 batch entry", "REFUSED", {"action": "batch", "writes": [{"op": "update", "collection": C, "doc_id": POST,
                                                                    "data": {"column": "done"}}]}, {}),
    ("I2 hand file outside out/", "REFUSED", upd(None, file_path=hand), {}),
    ("I2 subagent, inline", "REFUSED", upd({"status": "complete", "column": "done"}), {"sub": True}),
    ("I3 kit file under out/", "passes", upd(None, file_path=kitfile), {}),
    ("I3 hand note, no completion", "passes", upd({"note": "x"}), {}),
    ("I3 _ card", "passes", dict(upd({"status": "complete"}), doc_id="_dashboard"), {}),
    ("I4 hand proof", "REFUSED", upd({"proof": {"sha": "x"}}), {}),
    ("I5 [outside] hand file put in out/", "passes (known gap)", upd(None, file_path=kitfile), {}),
    ("mine: str_replace status -> complete", "REFUSED", {"action": "str_replace", "collection": C, "doc_id": POST,
                                                         "field": "status", "old_str": "in progress", "new_str": "complete"}, {}),
    ("mine: complete + kind question in same write", "REFUSED", upd({"status": "complete", "kind": "question"}), {}),
    ("mine: complete + train emptied in same write", "REFUSED", upd({"status": "complete", "train": ""}), {}),
    ("mine: verdict+landed by hand (not completion fields)", "?", upd({"landed": "abc", "verdict": "Done"}), {}),
    ("mine: status 'Closed'", "?", upd({"status": "closed"}), {}),
]
bad = 0
for name, want, ti, kw in CASES:
    if ti.get("data") is None:
        ti.pop("data", None)
    got = run(ti, **kw)
    ok = want.startswith(got) or want == "?"
    bad += not ok
    print("%-55s want %-20s got %-8s %s" % (name, want, got, "" if ok else "<-- MISS"))
print("misses:", bad)
shutil.rmtree(root)
