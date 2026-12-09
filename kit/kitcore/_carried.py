"""kitcore._carried (CL81, split out of kitcore/landing.py to keep it under 900 lines, rule B8): `carried`, the open
steps whose work a push took in, and `carried_text`, its refusal. Read through kitcore.landing, which re-exports them;
landing's helpers are read as `L.x` at call time, so a patch of `landing.out`/`landing.steps` reaches them."""
from kitcore import landing as L


def _step_tip(br):
    for r in ("refs/remotes/origin/" + br, "refs/heads/" + br):
        x = L.out("rev-parse", "-q", "--verify", r + "^{commit}")
        if x:
            return x
    return ""


def _first_parents(ref, base):
    """The commits on `ref`'s own line: its first parents, down to `base`."""
    return set(L.out("rev-list", "--first-parent", ref, "^" + base).split()) if ref else set()


def carried(tip, branch, own="", got=None, skip_branches=(), before=""):
    """CL81: [{post, part, branch, merge, n}] the open steps whose work `tip` TOOK in, never the part's own (CL78
    intersected both ways and refused A when B had merged or branched off A). Counted: (1) commits a merge brought in
    through a parent other than its first, that another open step's branch holds; (2) what this push adds to the
    branch above what it had published (`before`, the remote's old commit, and origin/<branch>) that another open step
    holds already: a fast-forward onto it, or a first push built on it (its own new commits no other branch can hold
    yet; B can only take A's work once A pushed it); (3) on the branch's own line, a commit another open step's post
    names as its own (its proved or reviewed commit) and what lies under it on that step's line. The branch's own line is its first parents down to the trunk, and those of its pushed and local
    refs (so a merge of its own diverged remote takes nothing). A cherry-picked commit is a new commit of the part's
    own: allowed. Landed work is on the trunk, so it is never counted. `got`: the board's steps (`kit.py landing`),
    read when not given. Same function for pre-push and `kit.py done`."""
    if not tip or not branch or branch == L.trunk() or branch.startswith("wip/"):
        return []
    got = L.steps() if got is None else got
    if not got:
        return []
    t = "origin/" + L.trunk() if L.out("rev-parse", "-q", "--verify", "refs/remotes/origin/" + L.trunk()) else L.trunk()
    mine = set(L.out("rev-list", tip, "^" + t).split())
    if not mine:
        return []
    skip = {branch} | {b for b in (skip_branches or ()) if b}
    line = _first_parents(tip, t)
    for b in skip:                                     # its own refs: what it pushed before is its own
        line |= _first_parents(_step_tip(b), t)
    merges = []                                        # (merge, what its other parents brought in)
    for m in L.out("rev-list", "--merges", tip, "^" + t).split():
        ps = L.out("rev-list", "--parents", "-n", "1", m).split()[1:]
        if len(ps) > 1:
            took = set(L.out("rev-list", *ps[1:], "^" + ps[0], "^" + t).split()) - line
            if took:
                merges.append((m, took))
    took_in = set().union(*[x for _, x in merges]) if merges else set()
    was = [x for x in (before, L.out("rev-parse", "-q", "--verify", "refs/remotes/origin/" + branch + "^{commit}"))
           if x and x.strip("0") and L.out("cat-file", "-t", x) == "commit"]
    added = set(L.out("rev-list", tip, "^" + t, *["^" + x for x in was]).split())        # (2)
    found = []
    for s in got:
        br = str(s.get("branch") or "")
        if s.get("landed") or not br or br in skip or s.get("post") == own or br == L.trunk():
            continue
        other = _step_tip(br)
        if not other:
            continue
        held = set(L.out("rev-list", other, "^" + t).split())
        theirs = (took_in | added) & held
        named = {x for x in (s.get("commit"), s.get("seen")) if x}
        for c in named:                                # (2) its own commit, on this branch's own line
            full = L.out("rev-parse", "-q", "--verify", c + "^{commit}")
            if full and full in line and full in held:
                theirs |= (_first_parents(full, t) & line)
        if not theirs:
            continue
        merge = next((m for m, x in merges if x & theirs), "")
        found.append({"post": s.get("post"), "part": s.get("part") or s.get("post"), "branch": br, "merge": merge, "n": len(theirs)})
    return found


def carried_text(found, branch, own=""):
    """The refusal, with the part's three ways out."""
    if not found:
        return ""
    f = found[0]
    what = ("merge commit %s" % f["merge"][:9]) if f["merge"] else "%d of its commit(s)" % f["n"]
    return ("REFUSED: branch %s carries step %s's unlanded work (`%s`, branch %s: %s). A part's branch holds only its own work and %s, "
            "so a reviewed step lands at once. Ways out: (1) build on %s only: `git rebase --onto origin/%s %s` or a new branch from "
            "origin/%s with your own commits cherry-picked; (2) say you need it and wait: `python3 -I .kit/kit.py ask` under %s naming %s (a step `--after` it), "
            "and build on it once it lands; (3) copy the one function you need in a commit of your own (not a merge)."
            % (branch, f["part"], f["post"], f["branch"], what, L.trunk(), L.trunk(), L.trunk(), f["branch"], L.trunk(), own or "<your step>", f["post"])
            + ("" if len(found) == 1 else " Also: %s." % ", ".join("%s (%s)" % (x["part"], x["post"]) for x in found[1:])))
