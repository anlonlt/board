"""kit.py, piece cli (P3.4 option A): the command line: argparse and dispatch (main). Run by kit.py in its own
namespace, in the order of kit.PIECES; not importable alone."""
def main(argv=None):
    _usage_self()
    _argv = sys.argv[1:] if argv is None else list(argv)
    if _argv and _argv[0] == "batch":  # CN1: every batch starts with a canary (.kit/canary.py, scripts/canary.py here)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(__file__))
        script = next((p for p in (os.path.join(here, "canary.py"), os.path.join(here, "..", "scripts", "canary.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py batch: .kit/canary.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    if _argv and _argv[0] == "usage":  # CL37: the usage ledger lives in its own script (installed as .kit/usage.py)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(__file__))
        script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py usage: .kit/usage.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    ap = argparse.ArgumentParser(description="kit: the board's git copy and its lookups")
    ap.add_argument("--mirror", help="the copy's worktree (default $KIT_MIRROR, the config's mirror.path, or ../board-mirror)")
    ap.add_argument("--config", help="config/<project>.json (branch, stamps, owner and clerk names)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init")
    sp.add_parser("push")
    s = sp.add_parser("sync"); s.add_argument("dir"); s.add_argument("--at", required=True)
    s.add_argument("--full", action="store_true"); s.add_argument("--commit", action="store_true")
    s = sp.add_parser("mirror-sync", help="CL16: the board to its git copy (board-mirror) and pushed; --final now, else debounced in the background")
    s.add_argument("--final", action="store_true", help="now, waiting for it (end of a session)")
    s.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--db", default=None)
    s.add_argument("--no-cards", action="store_true", help="skip _dashboard and _trains (a subordinate web session)")
    s = sp.add_parser("sync-db"); s.add_argument("--db", default=None); s.add_argument("--at", default=None)
    s.add_argument("--full", action="store_true"); s.add_argument("--commit", action="store_true"); s.add_argument("--with-blobs", action="store_true")
    s.add_argument("--no-cards", action="store_true", help="skip _dashboard and _trains (subordinate web mode while local leads)")
    s = sp.add_parser("leader", help="local-leader precedence lease (board/leader.json on board-mirror): status | claim | heartbeat | release")
    s.add_argument("action", nargs="?", choices=["status", "claim", "heartbeat", "release", "turn", "state", "synced"], default="status")
    s.add_argument("--session", default=None); s.add_argument("--active-parts", type=int, default=None)
    s.add_argument("--mine", action="store_true", help="release: only a lease this session holds (end_session)")
    s.add_argument("--sig", default=None, help="synced: the occasion `leader state` named")
    s.add_argument("--no-push", action="store_true"); s.add_argument("--fetch", action="store_true"); s.add_argument("--json", action="store_true")
    s = sp.add_parser("receive"); s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--branch", default=None)
    s = sp.add_parser("publish"); s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--branch", default=None); s.add_argument("--db", default=None); s.add_argument("--at", default=None)
    s = sp.add_parser("diff"); s.add_argument("dump"); s.add_argument("--window", nargs=2)
    s = sp.add_parser("post"); s.add_argument("id"); s.add_argument("--head", type=int)
    s = sp.add_parser("open"); s.add_argument("--since", default="2000-01-01")
    s = sp.add_parser("since"); s.add_argument("t")
    s = sp.add_parser("session"); s.add_argument("post")
    s = sp.add_parser("reads"); s.add_argument("--at")
    s = sp.add_parser("doctor"); s.add_argument("--db", default=None); s.add_argument("--fix", action="store_true", help="repair missing add_repo, hook drift, and stale sibling portfolio paths")
    s = sp.add_parser("ledger", aliases=["playbook"], help="3-layer memory ledger: show|observe|decide|distil|propose|confirm|check|init")
    s.add_argument("action", choices=["show", "observe", "decide", "distil", "propose", "field", "broke", "moves", "open", "confirm", "check", "init",
                                       "fix", "kinds", "design", "scan", "cluster", "route"])
    s.add_argument("--post", default="", help="design: the step that knows most about that kind (D6: never a new step)"); s.add_argument("--train", default="")
    s.add_argument("--since", default="", help="scan: the commits after this ref (default: this branch's own)")
    s.add_argument("--keeps", default="", help="propose: exact rows that stay, under the principle"); s.add_argument("--not-for", dest="not_for", default="")
    s.add_argument("--refines", default="", help="the principle or field this one hardens; observe/decide: the live rule or decision this correction rewrites (EM5)")
    s.add_argument("--topic", default="", help="observe/decide: the topic of a rule (one live rule per topic, EM5; default: its theme)"); s.add_argument("--opens", default="", help="field: start, files:<glob>, moment:<m>")
    s.add_argument("--moment", default=""); s.add_argument("--ask", action="store_true", help="moves: one question post for all that is proposed"); s.add_argument("--deadline", default="")
    s.add_argument("target", nargs="?", default=None, help="id for confirm/propose or summary for observe/decide")
    s.add_argument("--summary", default=""); s.add_argument("--quote", default=""); s.add_argument("--source", default="")
    s.add_argument("--scope", default=None, help="all|project|role:<r>|train:<t>|files:<glob> (observe: project; propose: the rows' own)"); s.add_argument("--theme", default=""); s.add_argument("--kind", default="observation")
    s.add_argument("--enforced-by", dest="enforced_by", default="", help="test:|hook:|code:|refusal: (none: the entry is open, EM1)"); s.add_argument("--because", default=""); s.add_argument("--rejected", default="")
    s.add_argument("--check", dest="design_check", default="", help="design: the check (test:<file>[::Class.test], hook:, refusal:<file>#<text>) on main or the step's branch")
    s.add_argument("--breaks", dest="design_breaks", default="", help="design: a command that breaks what the check guards; the check must then fail")
    s.add_argument("--replaces", default=""); s.add_argument("--subsumes", default="", help="comma-separated observation/rule ids")
    s.add_argument("--min-cluster", dest="min_cluster", type=int, default=3); s.add_argument("--role", choices=list(ROLES), default=None)
    s.add_argument("--widen", action="store_true", help="propose: a scope wider than the rows'")
    s.add_argument("--by", default="", help="confirm: the id of the owner's comment or Like that says yes"); s.add_argument("--db", default=None)
    s.add_argument("--json", dest="as_json", action="store_true")
    s.add_argument("--due", action="store_true", help="route: only say whether a routing is due (exit 0 due, 1 not)")
    s.add_argument("--apply", action="store_true", help="route: record it (pending designs, pieces, the log row)")
    s.add_argument("--force", action="store_true", help="route: plan even when the counter says it is not due")
    s = sp.add_parser("attach"); s.add_argument("repo"); s.add_argument("--no-clone", action="store_true")
    s = sp.add_parser("web-env"); s.add_argument("action", nargs="?", choices=["ask"]); s.add_argument("--id", dest="env_id")
    s = sp.add_parser("branches"); s.add_argument("--delete", action="store_true")
    s = sp.add_parser("whoami"); s.add_argument("name", nargs="?", default="")
    s = sp.add_parser("compact"); s.add_argument("--days", type=int, default=30); s.add_argument("--dry-run", action="store_true")
    s.add_argument("--no-board", action="store_true", help="post nothing: open awaits points and issues stay in memory")
    s = sp.add_parser("report"); s.add_argument("--db", default=None)
    s = sp.add_parser("portfolio"); s.add_argument("--config", dest="portfolio_config", default=None); s.add_argument("--roots", nargs="*", default=[])
    s = sp.add_parser("link", help="CL56: the one link an outside AI gets for a post (its invite: drop box, result)"); s.add_argument("post"); s.add_argument("--hours", type=float, default=72); s.add_argument("--url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("queue"); s.add_argument("--runner", default=None); s.add_argument("--for", dest="for_owner", default=None); s.add_argument("--db", default=None); s.add_argument("--unblocked", action="store_true", help="Exclude cards with unresolved blocked_by dependencies")
    s.add_argument("--gate", action="store_true", help="CL62: the start-now steps this orchestrator neither launched nor held (exit 1 when any), with the commands")
    s = sp.add_parser("search"); s.add_argument("query"); s.add_argument("--db", default=None); s.add_argument("--limit", type=int, default=25)
    s = sp.add_parser("train", aliases=["track"]); s.add_argument("target"); s.add_argument("--zoom", default=None); s.add_argument("--db", default=None); s.add_argument("--json", dest="as_json", action="store_true")
    s.add_argument("--brief", action="store_true", help="two lines a step and the current one (the default)")
    s.add_argument("--sections", nargs="*", default=None, metavar="PART", help="verdict, bars, artifacts, issues, check, breaks, handoff of these steps (none named: of all)")
    s.add_argument("--full", nargs="+", default=None, metavar="PART", help="these steps whole, with their comments, uncut")
    s = sp.add_parser("ask", help="one question post in his lane: options, default, deadline")
    s.add_argument("--title", required=True); s.add_argument("--body", default=""); s.add_argument("--option", action="append", default=[])
    s.add_argument("--default", default=""); s.add_argument("--deadline", default=""); s.add_argument("--needs", default="")
    s.add_argument("--about", default=""); s.add_argument("--train", default=""); s.add_argument("--priority", type=int, default=1)
    s = sp.add_parser("land", help="a reviewed step's branch onto the trunk"); s.add_argument("post", nargs="?", default="")
    s.add_argument("--all", action="store_true", help="G1: the owner's \"merge everything\": every step that may land, each "
                   "one without its real run named on the board first (needs --said)")
    s.add_argument("--said", default="", help="G1: his words that asked to merge everything")
    s.add_argument("--bg", action="store_true", help="BG1: run detached; the next `kit.py resume` shows the result once")
    s = sp.add_parser("red", help="the red-on-main steps of old (--list), closed when their suite passes (--green); until P4.2")
    s.add_argument("suite", nargs="*", default=[])
    s.add_argument("--main", default=""); s.add_argument("--list", action="store_true")
    s.add_argument("--green", action="store_true", help="RM1: these suites passed on main (--main): their open red steps close")
    s.add_argument("--db", default=None)
    s = sp.add_parser("reviewed", aliases=["inspected"], help="a review's verdict, with the commit it read (CL71)"); s.add_argument("post")
    s.add_argument("verdict", choices=("continue", "redirect", "stop")); s.add_argument("--review-id", required=True)
    s.add_argument("--commit", default=None, help="the commit the review read (default: its branch's tip on origin)")
    s = sp.add_parser("facts", help="BT2: git writes the board: each step's status and landed stamp from its own commits on the trunk")
    s.add_argument("--dry", action="store_true"); s.add_argument("--db", default=None)
    s = sp.add_parser("integrated", help="IA1: where each step stands against the trunk: on it, superseded or missing (with why)")
    s.add_argument("posts", nargs="+"); s.add_argument("--by", default=""); s.add_argument("--ref", default="HEAD")
    s.add_argument("--state", choices=INTEGRATED_STATES, default=None); s.add_argument("--commit", default="")
    s.add_argument("--why", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("landing", help="JSON: which steps may reach the trunk"); s.add_argument("--post", default=None)
    s.add_argument("--branch", default=None); s.add_argument("--mark", default=None, help="landed at this commit"); s.add_argument("--db", default=None)
    s.add_argument("--all-anyway", dest="all_anyway", default=None, help="G1: the owner's \"merge everything\" (his words): "
                   "each step held only by its pending real run is named on the board and may land")
    sp.add_parser("save", aliases=["backup"], help="the work in progress to wip/<branch> now")
    s = sp.add_parser("checkpoint", help="commit in-progress work on the step's branch (never on trunk); with the post: "
                      "pushed, and the post stamped with branch, commit and time (CL17)")
    s.add_argument("post_id", nargs="?", default=None, help="the step's post: push and stamp it (CL17)")
    s.add_argument("--post", default=None); s.add_argument("-m", "--message", default=None)
    s.add_argument("--push", action="store_true"); s.add_argument("--no-push", action="store_true")
    s.add_argument("--quiet", action="store_true")
    s.add_argument("--on-step-branch", action="store_true")
    sp.add_parser("keep", help="the board here into git: committed and pushed")
    s = sp.add_parser("guide", help="a case of the orchestrator's guide (no case: their list)"); s.add_argument("case", nargs="?", default=None)
    s = sp.add_parser("fresh", help="CL53: fetch origin; say when this checkout is behind its trunk or on a stale branch, "
                      "and move the trunk forward when that loses nothing (once a session; --again: now)")
    s.add_argument("--session", default=None); s.add_argument("--again", action="store_true")
    s = sp.add_parser("resume"); s.add_argument("--db", default=None); s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--session", default=None, help="your session id: resume flags an _orchestrator post naming another")
    s.add_argument("--role", choices=list(ROLES), default=None, help="what that role needs, nothing else (CL32)")
    s.add_argument("--post", default=None, help="--role part|review: the step's post (default: this branch's)")
    s.add_argument("--full", action="store_true", help="the whole resume, not only what changed since this session's last one (M5)")
    s.add_argument("--brief", action="store_true", help="P3.2: the baton only (at most 3,000 bytes): a part's brief, or the "
                   "orchestrator's questions, the owner's comments, steps ready to land, held or blocked steps")
    s.add_argument("--section", default=None, help="P3.2: one ## section of the whole resume (its heading's start)")
    s.add_argument("--redo", action="store_true", help="LS2: first, this week's redo by cause (resume no longer opens with it; "
                   "a repeat of a counted cause is said just in time)")
    s.add_argument("--check", action="store_true", help="RA1: check what resume's trains say against git (each step's own "
                   "commits on the trunk, its landed stamp), read-only; non-zero when one line is false")
    s = sp.add_parser("lessons", help="the lessons a role needs (--role), or `check`: refuse untagged lessons and "
                      "lessons only a project doc holds")
    s.add_argument("action", nargs="?", choices=["list", "check", "replace", "keep", "review"], default="list")
    s.add_argument("ids", nargs="*", default=[], help="replace: the one that wins, then the one that goes; keep: the one still true")
    s.add_argument("--role", choices=list(ROLES)); s.add_argument("--files", nargs="*", default=None)
    s.add_argument("--days", type=int, default=None, help="check/review: unconfirmed for more than this (kit.memory.review_days)")
    s.add_argument("--post", action="store_true", help="review: the list as one question post on the board")
    s.add_argument("--ask", action="store_true", help="check: one question post: which one of each pair wins")
    s.add_argument("--enforced", action="store_true", help="list: also the lessons a check enforces, which resume and a plain "
                   "list count in one line instead of printing (EM6)")
    s.add_argument("--db", default=None)
    s = sp.add_parser("lesson", help="add a lesson to the memory, tagged with its roles")
    s.add_argument("action", choices=["add"]); s.add_argument("id"); s.add_argument("--roles", required=True)
    s.add_argument("--title", required=True); s.add_argument("--text", required=True)
    s.add_argument("--files", default=""); s.add_argument("--from", dest="frm", default="")
    s.add_argument("--replaces", default="", help="the lesson or ledger entry this one replaces: it goes to the archive")
    s.add_argument("--check", default="", help="what enforces it: test:<file>[::Class.test] | hook:<name> | code:<file>[#text] | "
                   "refusal:<file>#<text> (`;` between several); without it the lesson is unchecked and a check is proposed")
    s = sp.add_parser("carte", aliases=["blueprint"], help="P3.3: generated module index (one line per module: docstring line 1 + public names, no line cap)")
    s.add_argument("--root", default=None)
    s.add_argument("--external", action="store_true", help="include external workflow summary on consumer projects")
    s = sp.add_parser("commands", help="the kit's commands: the topics, or those a word finds (`all`)")
    s.add_argument("word", nargs="?", default=None)
    s = sp.add_parser("adopt", help="once: give every post made before the kit's trains its train (from its part)")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--db", default=None)
    s = sp.add_parser("artifact", help="an Artifact board (CL91, no sync layer): post <id> (your post's pinned write) | "
                      "read (the board read a session starts from, then what it saved into the local copy) | "
                      "where (the url and collection prefix every write uses: `<prefix>posts`)")
    s.add_argument("action", choices=["post", "read", "where"]); s.add_argument("args", nargs="*")
    s.add_argument("--again", action="store_true", help="post: after REFUSED TWICE, re-read once more")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("reconcile", help="the board here vs its git copy: the newer copy of each post and comment wins")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--branch", default=None)
    s.add_argument("--db", default=None); s.add_argument("--no-push", action="store_true")
    s = sp.add_parser("cards", help="rebuild \"Where we are\" and the trains if they differ from the posts; one line, "
                      "with the sessions to archive (no agent)")
    s.add_argument("--db", default=None)
    s.add_argument("--plan", action="store_true", help="print the exact scoped ArtifactData calls for the kit-cards agent")
    s.add_argument("--out-dir", default=None, help="folder to embed in --plan calls (default: $D)")
    s = sp.add_parser("trains", aliases=["tracks"], help="a train is one goal: new <id> --goal, close <id> --why, or list them")
    s.add_argument("action", nargs="?", choices=["list", "new", "close"], default="list"); s.add_argument("train", nargs="?")
    s.add_argument("--goal", default=""); s.add_argument("--why", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("capacity", help="the device's session cap (.kit/device.py): --gate exits 1 when no slot is free")
    s.add_argument("--gate", action="store_true"); s.add_argument("--json", action="store_true")
    s = sp.add_parser("launch", help="start a part: its post in progress + Trains row running, then claude --bg (CLI), "
                      "invoke_subagent (agy), or the create_session call (web)")
    s.add_argument("post"); s.add_argument("--session-id", default=None, help="web: the id create_session returned")
    s.add_argument("--web", action="store_true", default=None); s.add_argument("--cli-run", dest="web", action="store_false")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--model", default=None); s.add_argument("--reset", action="store_true")
    s.add_argument("--take", action="store_true", help="the step's other session ended (checked) or its person agreed: take it over")
    s.add_argument("--anyway", default=None, help="R6: launch out of the queue's order; the reason is recorded on the post")
    s.add_argument("--continue", dest="cont", action="store_true", help="CL17: a crashed part, again on its own branch "
                   "(its work and checkpoints), told to continue from the checklist in its post")
    s.add_argument("--why", default="", help="CL89: why a step is launched again (its redo row's cause; none: the kit)")
    s.add_argument("--differs", default=None, help="LN1: the step's differs line (what it does differently from the train's "
                   "done steps), written on the post in this same call")
    s.add_argument("--recorded", action="store_true", help=argparse.SUPPRESS)     # LN1: the create_session hook's call
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    s.add_argument("--post-file", default=None, help=argparse.SUPPRESS)
    s = sp.add_parser("claim", help="this orchestrator takes steps: its address on each post, their parts and reviews report to it "
                      "(CL49); several posts or --all-running: one Artifact read and one batch write for all (CB1)")
    s.add_argument("post", nargs="*"); s.add_argument("--all-running", action="store_true", help="every running step on the board")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s.add_argument("--json", action="store_true")
    s = sp.add_parser("handover-mark", help="CL93: handover.py, before its last board sync: this orchestrator leaves; its "
                      "address goes on _orchestrator so the successor's resume (any container, same device) inherits its running parts")
    s.add_argument("--name", default=""); s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("acted", help="M16: what you did with a review's finding (a message to its part, or dropped: why); the Stop gate counts it")
    s.add_argument("review_id"); s.add_argument("--how", default=""); s.add_argument("--db", default=None)
    s = sp.add_parser("hold", help="CL62: do not launch this start-now step yet, and say why (on the post, in resume, to the owner)")
    s.add_argument("post"); s.add_argument("--why", default=""); s.add_argument("--release", action="store_true")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None)
    s = sp.add_parser("redo", help="CL89: the redo log: show the rows by cause / refused|passed a command for a step (the "
                      "kit calls these itself: done, launch --continue; `sync` and `push` rows are older: CL91 removed artifact sync and the "
                      "pre-push hook refuses nothing since 854a059d) / relaunch / raise: hand each cause hit twice with no step on the board / reclassify: rows filed under an old kind")
    s.add_argument("action", choices=["show", "refused", "passed", "relaunch", "raise", "reclassify", "jit", "link"]); s.add_argument("--post", default="")
    s.add_argument("--cause", default="", help="jit: \"<fault>: <kind>\"; prints its line once a session, or nothing (LS2); link: the cause a step covers (CU1)")
    s.add_argument("--session", default=None, help="jit: the session the line is said to")
    s.add_argument("--cmd", dest="redo_cmd", default="done", choices=["done", "sync", "push"]); s.add_argument("--why", default="")
    s.add_argument("--days", type=int, default=7); s.add_argument("--db", default=None); s.add_argument("--json", action="store_true")
    s = sp.add_parser("loop", help="LG1: a part stopped by a loop reports it (kind and evidence in its post, branch pushed, one line "
                                   "for the orchestrator); the orchestrator records its decision with --decide")
    s.add_argument("post"); s.add_argument("--kind", default=""); s.add_argument("--why", default="")
    s.add_argument("--evidence", action="append", default=[]); s.add_argument("--decide", default="")
    s.add_argument("--note", default=""); s.add_argument("--no-push", action="store_true")
    s.add_argument("--board-url", default=None); s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    s = sp.add_parser("unreached", help="a part's report did not reach its orchestrator: its post says so, every resume lists it (CL49)")
    s.add_argument("post"); s.add_argument("--why", default=""); s.add_argument("--board-url", default=None)
    s.add_argument("--token", default=None); s.add_argument("--json", action="store_true")
    sp.add_parser("permission-mode", help="the permission mode the kit starts Claude Code sessions in")
    s = sp.add_parser("sessions", help="CL64: `record` list_sessions' JSON (a file, or stdin) so resume shows each web "
                      "part by its status_bucket for 30 min; `show` the record")
    s.add_argument("action", choices=["record", "show"]); s.add_argument("--file", default=None)
    s = sp.add_parser("sub", aliases=["item"], help="a step's pieces, lines on its post: by number or title"); s.add_argument("post"); s.add_argument("title", nargs="+")
    s.add_argument("--why", default="", help="why a piece the task names is dropped"); s.add_argument("--known", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--status", default="open"); s.add_argument("--was", default="", help="its title until now"); s.add_argument("--db", default=None)
    s = sp.add_parser("form", help="a step's result as a file, half filled: fill it, `done` sends and checks it"); s.add_argument("post")
    s.add_argument("--doing", default="", help="turn 1: the step is in progress, in this session's name"); s.add_argument("--db", default=None)
    s = sp.add_parser("done"); s.add_argument("post"); s.add_argument("--db", default=None)
    s.add_argument("--bg", action="store_true", help="BG1: run detached; the next `kit.py resume` shows the result once")
    s = sp.add_parser("audit", help="P2.2 Stage 1: rg hits classed + tests, onto the post before the first code edit")
    s.add_argument("post"); s.add_argument("--query", action="append", default=[]); s.add_argument("--save", action="store_true"); s.add_argument("--db", default=None)
    s = sp.add_parser("goal-test", help="G1: run a step's [goal] case's tests and record whether they read real data, on the post")
    s.add_argument("post"); s.add_argument("--db", default=None); s.add_argument("--no-record", action="store_true")
    s = sp.add_parser("pair"); s.add_argument("post"); s.add_argument("--answer", default=None); s.add_argument("--db", default=None)
    s = sp.add_parser("sections"); s.add_argument("--db", default=None)
    s = sp.add_parser("step", aliases=["job"], help="the train is the task list: new | start | complete | drop")
    s.add_argument("action", choices=["new", "start", "complete", "gate", "drop", "open", "differs", "find", "prompt"]); s.add_argument("post", nargs="?")
    s.add_argument("--train"); s.add_argument("--part"); s.add_argument("--title", default="")
    s.add_argument("--task", default=""); s.add_argument("--task-file"); s.add_argument("--parent")
    s.add_argument("--source", action="append", default=[]); s.add_argument("--model")
    s.add_argument("--no-review", action="store_true"); s.add_argument("--db", default=None)
    s.add_argument("--milestone", action="store_true", help="SW1: a milestone step: its own review at completion under "
                   "kit.review.auto milestone (the default); on an existing step, makes it one")
    s.add_argument("--keep-whole", default=None, help="why a step the split check flags must stay one part (recorded)")
    s.add_argument("--keep-train", default=None, help="why a step goes on a train the train check refuses (recorded)")
    s.add_argument("--damage", default=None, help="R6: what was lost or put at risk, and who found it (a review, a done, "
                   "the owner): the step goes to the top of the queue")
    s.add_argument("--after", action="append", default=[], help="R6: a part this step waits on (it builds on its work)")
    s.add_argument("--no-after", default=None, help="M16: why this step does not wait on the open steps its words name "
                   "(recorded on the post); without it such a step new is refused")
    s.add_argument("--kind", choices=["bug", "feature"], default=None, help="R6: when the task's words do not say it")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s.add_argument("--board", default=None, help="an attached board's id (repos/<id>/ in the Artifact): the step goes "
                   "on its train (default: this board, or the one attached board that holds the train)")
    s = sp.add_parser("review", aliases=["inspect"]); s.add_argument("post", nargs="?"); s.add_argument("--train", default=None)
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--force", action="store_true"); s.add_argument("--db", default=None)
    s.add_argument("--session-id", default=None, help="web: the review's session, once create_session answered")
    s.add_argument("--cli", choices=["agy", "claude"], default=None)
    s = sp.add_parser("welcome")
    s.add_argument("--runtime", choices=WELCOME_RUNTIMES, default=None)
    s.add_argument("--post", action="store_true", help="Post welcome-<runtime>-1 under _orchestrator (idempotent)")
    s.add_argument("--board-url", default=None)
    s.add_argument("--token", default=None)
    s.add_argument("--project", default=None)
    s.add_argument("--memory-dir", default=None)
    s.add_argument("--launcher", dest="launcher", default=None, help="Override one-word launcher command")
    s.add_argument("--talk", default=None)
    s.add_argument("--at", default=None)
    a = ap.parse_args(argv)
    # P3.7: Glossary CLI aliases resolve to their canonical subcommands (old words stay working; no wire-key changes).
    _cmd_aliases = {
        "job": "step",
        "track": "train",
        "tracks": "trains",
        "item": "sub",
        "blueprint": "carte",
        "playbook": "ledger",
        "inspect": "review",
        "inspected": "reviewed",
        "backup": "save",
    }
    a.cmd = _cmd_aliases.get(a.cmd, a.cmd)
    if a.config:
        configure(a.config)
    elif os.path.exists(os.path.join(ROOT, ".kit", "config.json")):  # an installed kit: <project>/.kit/kit.py
        configure(os.path.join(ROOT, ".kit", "config.json"))
    if a.cmd != "fresh" and not getattr(a, "db", None) and _rule("artifact_steps"):
        board_up("kit.py " + str(a.cmd))
    if a.cmd == "fresh":
        sess = a.session
        if not sess and not sys.stdin.isatty():      # a SessionStart line of its own: Claude Code's payload on stdin
            try:
                sess = str((json.loads(sys.stdin.read() or "{}") or {}).get("session_id") or "") or None
            except (ValueError, OSError, AttributeError):
                sess = None
        lines, _ = checkout_fresh() if a.again and _rule("checkout_refetch") else checkout_fresh_once(session=sess)
        if lines:
            print("\n".join(lines))
        return 0
    if a.cmd == "resume" and getattr(a, "brief", False):   # P3.2: the baton reads only: no fetch, no stale gate
        print(resume_brief(mirror_dir(a), a.role or "orchestrator", post=a.post, db_path=a.db), end="")
        return 0
    if a.cmd == "resume" and not getattr(a, "db", None):
        # CL53: before anything else, this checkout is on the newest code (or the first line says why not)
        try:
            lines, _ = checkout_fresh_once(session=getattr(a, "session", None))
        except Exception as e:  # noqa: BLE001 - M15: said, never swallowed (the rest of resume still runs)
            lines = ["## FIRST: the check that this checkout is on the newest code failed: %s" % e]
        if lines:
            print("\n".join(lines) + "\n")
    m = mirror_dir(a)
    if a.cmd in STALE_GATED and not getattr(a, "db", None):   # --db: a named database, not the Artifact's copy
        # CL91: what the session's reads saved goes into the local copy first; then, if this copy was not read lately,
        # the one board read to make (filtered, bounded, to files), and this command again
        if artifact_here() and _read_files():
            with contextlib.suppress(Conflict, OSError, ValueError, urllib.error.URLError):
                artifact_ingest()
        why = stale_copy()
        if why:
            if a.cmd == "resume" and getattr(a, "role", "") == "part" and getattr(a, "post", None):
                # a part starts before its board is read here: its task is in git, and how to read the board is in how it works
                print("\n".join(part_prompt(a.post, {})) + "\n\n## The board here")
            try:
                calls = read_calls()
            except Exception:
                calls = []
            print("READ FIRST: %s. Make these %d ArtifactData call(s), exactly as printed (filtered, to files):\n" % (
                why, len(calls)))
            print(calls_text(calls, "this command again (it takes what they saved into the local copy; "
                                    "KIT_STALE_OK=1 reads the old copy anyway)."), end="")
            return 3
    if a.cmd == "resume":
        rc = _startup_guard(a, m)                     # M15: no git or no board here is said, and the command stops
        if rc:
            return rc
        if a.check:                                   # RA1: resume's accountability check, read-only
            bad = resume_check(_load_board_docs(m, db_path=a.db)[0])
            print("resume --check: %s" % ("%d line(s) of resume are false against git:\n" % len(bad) + "\n".join(
                "- " + x for x in bad) if bad else "every open step agrees with git"))
            return 1 if bad else 0
    if a.cmd == "init":
        msg = init(m); print(msg)
        return 1 if msg.startswith("FAILED") else 0
    if a.cmd == "push":
        r = git(m, "push", "-u", "origin", BRANCH)
        print((r.stdout + r.stderr).strip() or "pushed"); return r.returncode
    if a.cmd == "sync":
        with _sync_lock(m):
            r = sync(m, a.dir, a.at, a.full)
            print("sync %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((a.at,) + r))
            if a.commit:
                print(commit(m, "kit sync %s%s" % (a.at, " (full)" if a.full else "")))
        return 0
    if a.cmd == "mirror-sync":
        if a.worker:
            return mirror_sync_worker(m)
        if not a.final:
            mirror_sync_soon(db_path=a.db)
            print("mirror-sync: queued (debounced, in the background; log .kit/run/mirror-sync.log)")
            return 0
        if not _ms_enabled():
            print("mirror-sync: off here (KIT_MIRROR_SYNC=0, a test run, or mirror.auto false)")
            return 0
        res = mirror_sync_now(m, db_path=a.db, no_cards=True if a.no_cards else None)
        _ms_record(res, quiet=True)
        print("mirror-sync: %s%s" % ("" if res.get("ok") else "NOT DONE: ", res.get("why")))
        return 0                                   # never blocks the caller on the network; the line says it
    if a.cmd == "sync-db":
        at_val = a.at or zstamp(datetime.now(timezone.utc))
        with _sync_lock(m):
            r = sync_db(m, db_path=a.db, at=at_val, full=a.full, with_blobs=a.with_blobs, no_cards=a.no_cards)
            print("sync-db %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((at_val,) + r))
            if a.commit:
                print(commit(m, "kit sync-db %s%s" % (at_val, " (full)" if a.full else "")))
        return 0
    if a.cmd == "leader":
        if a.action in ("claim", "heartbeat"):
            res = leader_claim(m, session_id=a.session, active_parts=a.active_parts, push=not a.no_push)
            if not res.get("ok"):
                print(res["error"])
                return 1
        elif a.action == "release":
            res = leader_release(m, push=not a.no_push, mine=(a.session or whoami() or "") if a.mine else None)
            if a.mine and not res.get("released"):
                print("leader: %s" % res.get("note"))
                return 0
        elif a.action == "turn":
            res = leader_turn(m, session=a.session, push=not a.no_push)
            print("leader turn: %s%s" % (res.get("action"), (" (%s)" % res["note"]) if res.get("note") else ""))
            if res.get("push_error"):
                print("leader: NOT pushed: %s" % res["push_error"])
            return 0
        elif a.action == "state":
            st = artifact_sync_state(m)
            st = dict(st, role=_rule("leader_role"), active=bool(st["leader"].get("active")),
                      local_running=[p for p, _ in st["local_running"]])
            print(json.dumps(st, ensure_ascii=False, default=str))
            return 0
        elif a.action == "synced":
            res = leader_synced(m, sig=a.sig if a.sig is not None else artifact_sync_state(m)["sig"], push=not a.no_push)
        else:
            res = read_leader(m, fetch=a.fetch)
        if res.get("push_error"):
            print("leader: NOT pushed to origin/%s: %s" % (BRANCH, res["push_error"]))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        elif res.get("active"):
            print("leader: local (%s on %s, heartbeat %sm ago, ttl %dm; web runs subordinate git-only, Artifact sync paused)" % (
                res.get("platform") or "local", res.get("device") or "?", res.get("age_min"), res.get("ttl_minutes") or LEADER_TTL_MIN))
        elif res.get("artifact_sync_due"):
            print("leader: none (local released %s; Artifact sync due)" % (res.get("released_at") or "?"))
        elif res.get("stale"):
            print("leader: stale (local heartbeat %sm ago > %dm ttl; web may resume Artifact sync)" % (
                res.get("age_min"), res.get("ttl_minutes") or LEADER_TTL_MIN))
        else:
            print("leader: none (single/web mode)")
        return 0
    if a.cmd == "carte":
        return _carte_cmd(a)
    if a.cmd == "whoami":
        print(whoami(a.name))
        return 0
    if a.cmd == "branches":
        out, rc = merged_branches(delete=a.delete)
        print(out)
        return rc
    if a.cmd == "web-env":
        out, rc = web_env_cmd(a.action, a.env_id)
        print(out)
        return rc
    if a.cmd == "attach":
        out, rc = attach_repo(a.repo, clone=not a.no_clone)
        print(out)
        return rc
    if a.cmd == "doctor":
        out, rc = doctor(m, db_path=a.db, fix=a.fix)
        print(out)
        return rc
    if a.cmd == "ledger":
        led = _load_ledger_mod()
        if led is None:
            print(json.dumps({"error": "ledger.py not found in .kit/ or kit/"}))
            return 1
        mdir = _resolve_memory_dir()
        if a.action == "init":
            res = led.init_ledger(mdir)
        elif a.action == "show":
            if a.role:
                lines = led.format_resume(mdir, a.role, kit_root=ROOT)
                print("\n".join(lines).strip() or "(empty ledger for role %s)" % a.role)
                return 0
            entries = led.load_entries(mdir, kit_root=ROOT)
            if a.as_json:
                print(json.dumps(entries, indent=2, ensure_ascii=False))
            else:
                print(led.render_ledger(entries) if entries else "(empty ledger)")
            return 0
        elif a.action in ("observe", "decide"):
            kind = "decision" if a.action == "decide" else a.kind
            summary = a.summary or a.target or ""
            res = observe_rule(led, mdir, summary, kind, a)
        elif a.action == "fix":                          # M10: one fix, its kind
            res = led.record_fix(mdir, a.theme or a.kind if a.kind != "observation" else a.theme, a.summary or a.target or "", a.source, quote=a.quote)
        elif a.action == "kinds":
            st = design_steps(a.db)
            res = {"fixes": led.fix_kinds(mdir, kit_root=ROOT, steps=st, root=ROOT), "rules": led.owner_rules(mdir, kit_root=ROOT, steps=st, root=ROOT),
                   "decisions": [{"id": d["id"], "summary": d["summary"], "check": d["check"], "files": d["files"]} for d in led.decisions(mdir, kit_root=ROOT)]}
        elif a.action == "scan":
            res = scan_fix_commits(since=a.since or None)
        elif a.action == "cluster":                      # EM3 layer 1: session end, no model call
            res = led.cluster(mdir)
            if not a.as_json:
                print("cluster: %s%s" % ("filed new entries; " if res.get("wrote") else "", ("routing due: " + res["due"]) if res["due"] else "no routing due"))
                return 0
        elif a.action == "route":                        # EM3 layer 2: the kit-route agent's command
            if a.due:
                c = led.routing_counter(mdir)
                print(ROUTE_AGENT_LINE % c["due"] if c["due"] else "route: not due")
                return 0 if c["due"] else 1
            res = memory_route(apply=a.apply, db_path=a.db, force=a.force)
            if not a.as_json:
                print(route_line(res))
                for x in res.get("send") or []:
                    print("then: " + x)
                return 1 if res.get("error") else 0
        elif a.action == "design":
            res = plan_design(a.target or a.theme, post=a.post, train=a.train, db_path=a.db, check=a.design_check,
                              breaks=a.design_breaks)
        elif a.action == "distil":
            res = {"clusters": led.distil_candidates(mdir, min_cluster=a.min_cluster)}
        elif a.action == "propose":
            sub_ids = [x.strip() for x in a.subsumes.split(",") if x.strip()]
            res = led.propose_principle(mdir, a.summary or a.target or "", sub_ids, scope=a.scope, theme=a.theme, widen=a.widen,
                                        keeps=[x.strip() for x in a.keeps.split(",") if x.strip()], not_for=a.not_for, refines=a.refines)
        elif a.action == "field":
            res = led.propose_field(mdir, a.summary or a.target or "", [x.strip() for x in a.subsumes.split(",") if x.strip()], a.theme, a.opens,
                                    not_for=a.not_for, refines=a.refines)
        elif a.action == "broke":
            res = led.broke(mdir, a.target or "", a.source)
        elif a.action == "open":
            print(field_text(a.moment or a.target or "", a.role or "part") or "(no field opens then)")
            return 0
        elif a.action == "moves" and a.ask:
            prop = [e for e in led.load_entries(mdir) if e["status"] == "proposed" and e["kind"] in ("principle", "field")]
            if not prop:
                res = {"error": "nothing is proposed: `kit.py ledger moves`, then propose or field"}
            else:
                body = "\n".join("- **%s** (%s, from %s%s%s): %s" % (e["id"], e["kind"], ", ".join(e["subsumes"]), ("; keeps exactly " + ", ".join(e["keeps"])) if e.get("keeps") else "",
                                  ("; opens at " + e["opens"]) if e.get("opens") else "", e["summary"]) for e in prop)
                res = ask("Your rules: %d proposed move(s)" % len(prop), "Nothing loads differently until you say yes.\n\n" + body,
                          ["Leave them", "Yes to all"], "Leave them", a.deadline, needs="direction", priority=3)
        elif a.action == "moves":
            res = {"moves": led.moves(mdir, min_cluster=a.min_cluster)}
        elif a.action == "confirm":
            why = _not_his_yes(m, a.by, db_path=a.db)
            res = {"error": why} if why else led.confirm_principle(mdir, a.target or "", a.by, summary=a.summary or None)
        else:   # check
            res = led.check_ledger(mdir, root=ROOT)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 1 if res.get("error") or res.get("ok") is False else 0
    if a.cmd == "compact":
        print(compact_memory(days=a.days, dry_run=a.dry_run, board=False if a.no_board else None))
        return 0
    if a.cmd == "report":
        print(report_metrics(m, db_path=a.db), end="")
        return 0
    if a.cmd == "portfolio":
        print(portfolio_summary(config_path=a.portfolio_config, roots=a.roots), end="")
        return 0
    if a.cmd == "queue" and a.gate:                     # CL62: what the orchestrator's Stop hook asks
        allp = _all_posts(a.db)
        allc = _all_comments(a.db)
        txt = "\n\n".join(x for x in (unacted_refusal(unacted_reviews(allp, allc, trunk_messages())),
                                        start_now_refusal(start_now_unlaunched(allp)), design_gate("stop")) if x)
        print(txt or "OK: every start-now step is launched or held, every review finding acted on.")
        return 1 if txt else 0
    if a.cmd == "acted":
        r = acted(a.review_id, a.how, db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "hold":
        r = hold(a.post, why=a.why, release=a.release, url=a.board_url, token=a.token)
        if not r.get("ok"):
            print("Not held: %s" % r.get("error"))
            return 1
        print("released: %s goes back in the queue" % a.post if a.release else
              "held: %s (%s); resume, the queue and the board show it" % (a.post, (r["data"].get("held") or {}).get("why")))
        if r.get("post_calls"):
            print(r["post_calls"], end="")
        return 0
    if a.cmd == "link":
        r = outside_link(a.post, a.url, a.token, hours=a.hours)
        if r.get("error"):
            print(r["error"])
            return 1
        print(r["link"] + (("\nWarning: " + r["warning"]) if r.get("warning") else ""))
        return 0
    if a.cmd == "queue":
        if not a.runner and not a.for_owner:          # R6: the steps, ranked, each place with its why
            posts = _all_posts(a.db)
            fl = facts_lines(follow_facts(posts, _alive_for()))    # BT1: a dead session is never counted running
            print(queue_text(posts), end="")
            if fl:
                print("\n".join(fl))
            qcards = queue_cards(m, db_path=a.db, unblocked_only=a.unblocked)
            if not qcards.endswith(": 0 open cards"):
                print("\n# Cards for a runner or a person\n" + qcards)
            return 0
        print(queue_cards(m, runner=a.runner, for_owner=a.for_owner, db_path=a.db, unblocked_only=a.unblocked))
        return 0
    if a.cmd == "search":
        print(search_all(a.query, db_path=a.db, limit=a.limit))
        return 0
    if a.cmd == "step":
        if a.action == "new":
            if not a.train or not a.part:
                print(json.dumps({"error": "step new needs --train and --part"}))
                return 2
            task = a.task
            if a.task_file:
                with open(a.task_file, encoding="utf-8") as fh:
                    task = fh.read()
            res = step_new(a.train, a.part, a.title or a.part, task=task, parent=a.parent, sources=a.source,
                           model=a.model, review=not a.no_review, db_path=a.db, cli=a.cli, board=a.board, keep_whole=a.keep_whole, keep_train=a.keep_train,
                           damage=a.damage, after=a.after, kind=a.kind, no_after=a.no_after, milestone=a.milestone)
        elif a.action == "open":
            res = {"steps": step_open(a.db)}
        elif a.action == "find":
            res = step_find(a.part or a.post, a.train, db_path=a.db)
        elif not a.post:
            res = {"error": "step %s needs a post id" % a.action}
        elif a.action == "differs":
            res = step_differs(a.post, a.task, db_path=a.db)
        elif a.action == "start":
            res = step_start(a.post)
        elif a.action == "drop":
            res = step_drop(a.post, db_path=a.db)
        elif a.action == "prompt":     # CL54: the prompt generated from the post, committed (agy, a step done by hand)
            p = _get_post(a.post, db_path=a.db)
            res = sync_step_prompt(a.post, p, cli=a.cli) if isinstance(p, dict) else {"error": "no post %s" % a.post}
            res["post"] = a.post
        elif a.action == "gate":
            why = step_gate(a.post, db_path=a.db)
            res = {"post": a.post, "ok": not why, "why": why}
        else:
            res = step_complete(a.post, db_path=a.db, cli=a.cli)
        print(json.dumps(res, ensure_ascii=False))
        bad = res.get("error") or res.get("ok") is False
        if not bad and a.action in ("new", "start", "complete", "drop") and not res.get("artifact_write"):
            mirror_sync_soon(db_path=a.db)         # CL16: the git copy follows every step change
        return 1 if bad else 0
    if a.cmd == "sections":
        print(sections(db_path=a.db))
        return 0
    if a.cmd == "sessions":
        if a.action == "show":
            rec = web_record()
            print(json.dumps(rec, indent=1) if rec else "no list_sessions record under %d min old: %s" % (LIFE_MIN, WEB_CHECK))
            return 0
        try:
            text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.read()
        except OSError as e:
            print("sessions record: cannot read %s (%s): nothing written" % (a.file, e))
            return 1
        rc, msg = sessions_record(text)
        print(msg)
        return rc
    if a.cmd == "permission-mode":
        print(permission_mode())
        return 0
    if a.cmd == "sub":
        res = subtask(a.post, a.title, a.status, was=a.was, db_path=a.db, why=a.why, known=a.known)
        print(json.dumps(res, ensure_ascii=False))
        if not res.get("error") and a.status == "done" and artifact_here() and not a.db:
            # the owner, 2026-12-01: a finished piece is on the board at once, never only in this copy until `done`
            try:
                print(artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        return 1 if res.get("error") else 0
    if a.cmd == "checkpoint":
        res = checkpoint(post=a.post_id or a.post, message=a.message, push=(a.push or bool(a.post_id)) and not a.no_push,
                         quiet=a.quiet, on_step_branch=a.on_step_branch, stamp=bool(a.post_id))
        if not a.quiet:
            print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if a.cmd == "form":
        rc, msg = form(a.post, doing=a.doing, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "goal-test":
        rc, res = goal_test(a.post, db_path=a.db, record=not a.no_record)
        print(goal_test_text(a.post, res))
        return rc
    if a.cmd == "audit":
        rc, msg = audit(a.post, a.query, save=a.save, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "done":
        ft = field_text("report")                         # before its verdict: what a report must be, while it can change
        if ft:
            print(ft + "\n")
        rc = _startup_guard(a, m)                         # M15: no git or no board is said, never "no such post"
        if rc:
            return rc
        if a.bg:
            return _bg_start("done", a.post)
        rc, msg = done(a.post, db_path=a.db)
        _landing_core.bg_record("done", a.post, rc, msg)   # BG1: only in a detached run
        print(msg)
        if artifact_here() and not a.db:
            # NL1: done sends its own post: its one write is the last thing it prints, never a "post, then done again"
            try:
                print("\n" + artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        if rc == 0:
            mirror_sync_soon(db_path=a.db)         # CL16
        return rc
    if a.cmd == "pair":
        rc, msg = pair(a.post, answer=a.answer, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "review":
        if not a.post and not a.train:
            print("kit.py review <post> | --train <train>")
            return 2
        if a.session_id and (a.post or a.train):
            # a train review's session goes on its train's post (_train-<train>), never on a step's post (2026-11-30: three
            # train reviews were recorded on the train's newest post)
            target = a.post if a.post and not a.train else "_train-" + a.train
            ok = _board_write("update", "posts", target, {"review_started": _now_z(), "review_session": a.session_id})
            print("review of %s: %s" % (target, "started (session %s)" % a.session_id if ok else "NOT RECORDED: the board did not take it"))
            return 0 if ok else 1
        rc, msg = review(a.post, train=a.train, dry_run=a.dry_run, force=a.force, db_path=a.db, cli=a.cli)
        print(msg)
        return rc
    if a.cmd == "artifact":
        if not _rule("artifact_steps") and not os.environ.get("KIT_ARTIFACT_ON_COMPUTER"):
            # CL51 / R5: the Artifact is Claude Code web's alone (PLATFORM_RULES['artifact_steps'])
            print("not on a computer: the Artifact is the Claude Code web session's. Here the local board is the board "
                  "(the git copy, board-mirror, carries it).")
            return 2
        if a.action == "where":
            # the kit-cards agent wrote Harmonize's top-level posts/_dashboard from the kit repo (prefix ignored)
            b = attached_board()
            if not b:
                print("no Artifact board here (no kit.artifact and no claude.ai board_url)")
                return 1
            print("url %s\nprefix %s\nposts %sposts\ncomments %scomments" % (b["url"], b["prefix"] or "(none)",
                                                                       b["prefix"], b["prefix"]))
            return 0
        try:
            if a.action == "post":
                if not a.args:
                    print("kit.py artifact post <post id>... [--again]")
                    return 2
                txt, _ = artifact_posts(a.args, url=a.board_url, token=a.token, again=a.again)   # CB1: one batch
                print(txt, end="")
                return 1 if txt.startswith("REFUSED TWICE") else 0
            if a.action == "read":
                if _read_files():
                    r = artifact_ingest(url=a.board_url, token=a.token)
                    print("Read into the local copy: %d taken, %d merged field by field (changed here too)." % (
                        r["taken"], r["merged"]))
                    return 0
                print(calls_text(read_calls(token=a.token), "`python3 -I .kit/kit.py artifact read` again (it takes "
                                                            "what they saved into the local copy)."), end="")
                return 0
        except (Conflict, urllib.error.URLError, OSError) as e:
            print("artifact %s: NOT DONE (%s)" % (a.action, e))
            return 1
        return 0
    if a.cmd == "reconcile":
        try:
            with _sync_lock(m) if os.path.isdir(m) else contextlib.nullcontext():
                r = reconcile(m, url=a.board_url, token=a.token, branch=a.branch, db_path=a.db, push=not a.no_push)
        except (Conflict, urllib.error.URLError, OSError) as e:
            print("reconcile: NOT DONE (%s); the board here is unchanged." % e)
            return 1
        print("Board vs git: %s; %d from git (newer there), %d new from git, %d kept from here (newer here); %s."
              % (r["status"], r["from_git"], r["added"], r["kept_here"], r.get("git", "")))
        return 0
    if a.cmd == "ask":
        res = ask(a.title, a.body, a.option, a.default, a.deadline, a.needs, a.about, a.train, a.priority)
        print(json.dumps(res, ensure_ascii=False))
        print(field_text("ask", "orchestrator"), file=sys.stderr)
        return 1 if res.get("error") else 0
    if a.cmd in ("launch", "land") and not getattr(a, "session_id", None):
        gate = design_gate(a.cmd)
        if gate:
            print(gate)
            return 1
    if a.cmd in ("launch", "land"):
        rc = _startup_guard(a, m)                     # M15: after the refusals that need neither git nor the board
        if rc:
            return rc
    if a.cmd == "reviewed":
        r = reviewed(a.post, a.verdict, a.review_id, a.commit)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "red":
        if a.list:
            rows = red_steps(_all_posts(a.db))
            print("\n".join("%s %s" % (pid, suite) for pid, suite, _ in rows) or "no suite red on main on the board")
            return 0
        if a.green:
            closed = red_close_green(_all_posts(a.db), a.suite, a.main)
            print("\n".join("red on main: closed %s (%s passed on main)" % c for c in closed) or "red on main: no open step for these")
            return 0
        print("red: only `--list` and `--green` remain (P3.1a): a suite red on main stops `land`, which names it; no step is "
              "recorded for it")
        return 2
    if a.cmd == "land":
        if a.all:
            if not a.said.strip():
                print("land --all: NOT LANDED: --said \"<his words>\" (the owner's \"merge everything\") is required: the "
                      "steps that land without their real run are named on the board with them")
                return 1
            rc, txt = _landing("land", "--all", "--said", a.said)
            print(txt)
            return rc
        if not a.post:
            print("land: name a post, or --all --said \"<his words>\"")
            return 2
        if a.bg:
            return _bg_start("land", a.post)
        rc, txt = _landing("land", a.post)
        _landing_core.bg_record("land", a.post, rc, txt)  # BG1: only in a detached run
        if rc and "NOT LANDED" in txt:
            record_refusal(a.post, txt)                  # CL78 (M10): counted by its kind
        print(txt)
        return rc
    if a.cmd == "save":
        rc, txt = _landing("save")
        print(txt)
        return rc
    if a.cmd == "facts":                                 # BT2: run at each trunk push, so the board says what git says
        posts = _all_posts(a.db)
        if not posts:
            print("facts: the board cannot be read here; nothing written")
            return 1
        ch = follow_facts(posts, _alive_for(), write=not a.dry)
        print("\n".join(facts_lines(ch) if not a.dry else ["- %s `%s`: %s -> %s" % (c["part"], c["post"], c["from"], c["to"]) for c in ch])
              or "facts: the board already says what git says")
        return 1 if any(c["ok"] is False for c in ch) else 0
    if a.cmd == "integrated":                            # IA1: no step left out, each said where it stands
        if a.state:
            rc = 0
            for pid in a.posts:
                ok, txt = integrated_write(pid, a.by, a.state, a.commit, a.why, a.ref, db_path=a.db)
                print(txt)
                rc = rc or (0 if ok else 1)
            return rc
        rows = integration_report(a.posts, _all_posts(a.db), a.ref)
        for r in rows:
            print("%-9s %-14s %s %s%s" % (r["part"] or "?", r["state"], (r["commit"] or "-")[:9], r["post"],
                                          (" - " + r["why"]) if r["why"] else ""))
        left = [r for r in rows if r["state"] == "left out"]
        print("%d of %d steps on %s or said why; left out: %s" % (len(rows) - len(left), len(rows), a.ref,
                                                                 ", ".join(r["post"] for r in left) or "none"))
        return 1 if left else 0
    if a.cmd == "landing":
        if getattr(a, "all_anyway", None) is not None:      # G1: the owner's "merge everything", said on the board first
            got = [s for s in landing_steps(_all_posts(a.db)) if s.get("held_real_only")]
            print(json.dumps({"noted": merge_all_note(a.all_anyway, [s["post"] for s in got], db_path=a.db)}, ensure_ascii=False))
            return 0
        if a.mark and a.post:
            fields = {"landed": a.mark, "landed_at": _now_z()}
            fields.update(landed_without_real_fields(a.post, _get_post(a.post, db_path=a.db) or {}))
            ok = _board_write("update", "posts", a.post, fields)
            print(json.dumps({"ok": ok, "steps": []}))
            return 0 if ok else 1
        del BOARD_ERRORS[:]
        posts = _all_posts(a.db)
        if not posts and BOARD_ERRORS:                    # M15: end_session reads this: "no step held" is never a guess
            print(json.dumps({"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}, ensure_ascii=False))
            return 1
        got = landing_steps(posts)
        for s in got:
            if s.get("found"):
                mark_landed(s)                              # CL71: the step is on the trunk: marked, here too
        print(json.dumps({"steps": [s for s in got if (not a.post or s["post"] == a.post) and (not a.branch or s["branch"] == a.branch)]}, ensure_ascii=False))
        return 0
    if a.cmd == "guide":
        print(guide(a.case), end="")
        return 0
    if a.cmd == "keep":
        txt, ok = keep(m)
        print(txt)
        return 0 if ok else 1
    if getattr(a, "db", None):
        global NAMED_DB
        NAMED_DB = a.db                            # CR-cl16: a named database is the whole board for this command
        os.environ["KIT_BOARD_GIT_READ"] = "0"
    if a.cmd in ("resume", "train") and not getattr(a, "db", None):
        # CL16: the board's git copy, fetched (now when this clone has no local board, else at most every 5 min)
        _no_db = not os.path.isfile(os.path.join(ROOT, ".kit", "board_data", "board.db"))
        _fetch_note = fetch_board_copy(force=_no_db) if not os.environ.get("KIT_TEST") or os.environ.get("KIT_MIRROR_FETCH") else ""
        import atexit

        def _say_source():
            line = board_source_line()
            if line and BOARD_SOURCE.get("kind") != "db":
                print(line + (" [%s]" % _fetch_note if _fetch_note else ""), file=sys.stderr if getattr(a, "as_json", False) else sys.stdout)
            elif _no_db and not BOARD_SOURCE:
                print("(no board here: no local board and no git copy origin/%s%s)" % (BRANCH, "; " + _fetch_note if _fetch_note else ""))
        atexit.register(_say_source)
    if a.cmd == "resume":
        if getattr(a, "redo", False):                 # LS2: the week's redo, only when asked
            print("\n".join(redo_week_lines()) or "No redo in the last 7 day(s).\n")
        # the _orchestrator check is the orchestrator's (a part's own session is never named there)
        sess = a.session or (os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
                             if os.environ.get("KIT_ROLE") == "orchestrator" else None)
        dsess = sess or a.session or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
        if getattr(a, "section", None):              # P3.2: one section of the whole resume, never a delta
            try:
                txt = (resume_role(m, a.role, post=a.post, db_path=a.db, cli=a.cli, session=sess) if a.role else
                       resume(m, db_path=a.db, cli=a.cli, session=sess))
            except PartStop as e:
                print("STOP: %s" % e)
                return 4
            print(_resume_core.full(txt, a.section), end="")
            return 0
        delta = resume_delta(m, role=a.role, session=dsess, db_path=a.db, cli=a.cli, full=a.full)
        if delta is not None:
            print(delta, end="")
            return 0
        if a.role:
            try:
                txt = resume_role(m, a.role, post=a.post, db_path=a.db, cli=a.cli, session=sess)
                print(txt, end="")
                if a.role == "part" and a.post and not a.db:
                    record_first_resume(a.post, txt)
            except PartStop as e:
                print("STOP: do not start the work. %s" % e)
                print("STOP: %s" % e, file=sys.stderr)
                return 4
        else:
            print(resume(m, db_path=a.db, cli=a.cli, session=sess), end="")
        return 0
    if a.cmd == "lessons":
        if a.action == "check":
            err = lessons_check()
            res = memory_checks(run=True)
            bad = [r for r in res if r["status"] == "fail"]
            err += ["%s: its check fails or what it names is gone: %s" % (r["id"], r["why"]) for r in bad]
            odd = [l for l in memory_check_text(a.days) if not l.startswith("REFUSED: ")]
            print("\n".join(["REFUSED: " + e for e in err] + odd) if err or odd else
                  "OK: every lesson is in the memory, tagged with its roles, every check passes, nothing in it disagrees")
            for r in res:
                if r["status"] == "unchecked":
                    print("UNCHECKED: %s since %s: nothing runs it (add `check:` naming its test, hook, refusal or code)" % (r["id"], r["since"]))
            sw = memory_sweep()                       # SW3: close what is fixed, flag dead names (the tests just ran)
            for line in sw:
                print(line)
            if res:
                print(memory_line())
            if a.ask:
                pairs = [c for c in memory_conflicts() if c["kind"] in ("contradiction", "authority")]
                if pairs:
                    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
                    body = "Two live rules that disagree: a session would meet both. Until you choose, both stay, flagged.\n\n" + \
                        "\n".join("- %s. %s" % (c["why"], c["ask"]) for c in pairs)
                    print(json.dumps(ask("Memory: %d pair(s) disagree, which one wins?" % len(pairs), body,
                                         ["Leave both flagged", "I answer under the post"], "Leave both flagged", deadline,
                                         needs="direction", train="memory", priority=2), ensure_ascii=False))
            return 1 if err or [l for l in odd if not l.startswith("REVIEW:")] or [l for l in sw if l.startswith(("DEAD", "COME BACK"))] else 0
        if a.action == "replace":
            if len(a.ids) != 2:
                print(json.dumps({"error": "lessons replace <the one that wins> <the one that goes>"}))
                return 2
            res = memory_replace(a.ids[0], a.ids[1])
            print(json.dumps(res, ensure_ascii=False))
            return 1 if res.get("error") else 0
        if a.action == "keep":
            res = [memory_keep(i) for i in a.ids] or [{"error": "lessons keep <id>...: the entries still true"}]
            print(json.dumps(res if len(res) > 1 else res[0], ensure_ascii=False))
            return 1 if any(r.get("error") for r in res) else 0
        if a.action == "review":
            if a.post:
                res = memory_review_post(a.days, db_path=a.db)
                print(json.dumps(res, ensure_ascii=False))
                return 1 if res.get("error") else 0
            days, old = memory_stale(a.days)
            print("\n".join("- %s (%s, %s): %s" % (i["id"], i["source"] or i["kind"], ("%d days" % i["age"]) if i["age"] is not None
                                                   else "never dated", _short(i["text"], 100)) for i in old)
                  or "(nothing unconfirmed for more than %d days)" % days)
            return 0
        les = lessons_for(a.role, a.files) if a.role else all_lessons()
        print("\n".join(_lesson_lines(les, a.role, a.enforced)))
        return 0
    if a.cmd == "lesson":
        res = lesson_add(a.id, a.roles.split(","), a.title, a.text, [f for f in a.files.split(",") if f.strip()], a.frm, a.check,
                         replaces=a.replaces)
        print(json.dumps(res, ensure_ascii=False))
        return 1 if res.get("error") else 0
    if a.cmd == "commands":
        print(commands_text(a.word), end="")
        return 0
    if a.cmd == "adopt":
        try:
            r = adopt_trains(url=a.board_url if hasattr(a, "board_url") else None, dry_run=a.dry_run, db_path=a.db, m=m)
        except Conflict as e:
            print("adopt: %s" % e, file=sys.stderr)
            return 2
        print(adopt_text(r), end="")
        return 0
    if a.cmd == "handover-mark":
        r = handover_mark(a.name, url=a.board_url, token=a.token)
        if not r.get("ok"):
            print("handover-mark: NOT written: %s" % r.get("error"))
            return 1
        print("handover-mark: _orchestrator.%s = %s; the successor's resume inherits its running parts" % (
            HANDOVER_KEY, json.dumps(r["record"])))
        if r.get("post_calls"):
            print(r["post_calls"].rstrip())
        return 0
    if a.cmd in ("claim", "unreached"):
        if a.cmd == "claim" and not a.post and not a.all_running:
            print("kit.py claim <post>... | --all-running")
            return 2
        r = (claim_many(list(a.post) + (running_posts(a.board_url, a.token) if a.all_running else []), url=a.board_url, token=a.token)
             if a.cmd == "claim" else unreached(a.post, why=a.why, url=a.board_url, token=a.token))
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1) if a.json else owner_text(a.cmd, r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "loop":
        r = (loop_decide(a.post, a.decide, a.note, url=a.board_url, token=a.token) if a.decide else
             loop_report(a.post, kind=a.kind, why=a.why, evidence=a.evidence or None, push=not a.no_push, url=a.board_url, token=a.token)
             if a.kind else loop_read(a.post, url=a.board_url, token=a.token))   # OF1: a bare call only reads
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1, default=str) if a.json else loop_text(r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "redo":
        return redo_cli(a)
    if a.cmd == "launch":
        r = launch(a.post, url=a.board_url, token=a.token, web=a.web, session_id=a.session_id, model=a.model, reset=a.reset,
                   cli=a.cli, post_file=a.post_file, take=a.take, anyway=a.anyway, cont=a.cont, why=a.why,
                   differs=a.differs, recorded=a.recorded)
        print(field_text("launch", "orchestrator"), file=sys.stderr)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else launch_text(r), end="" if not a.json else "\n")
        return 0 if r.get("ok") else 1
    if a.cmd == "cards":
        if getattr(a, "plan", False):
            rc, line = cards_plan(out_dir=getattr(a, "out_dir", None))
        else:
            rc, line = cards(db_path=a.db)
        print(line)
        return rc
    if a.cmd == "trains":
        if a.action == "new":
            res = trains_new(a.train, a.goal, db_path=a.db)
        elif a.action == "close":
            res = trains_close(a.train, a.why, db_path=a.db)
        else:
            posts = _all_posts(a.db)
            if not posts and BOARD_ERRORS:
                print(json.dumps({"error": "cannot read the board: %s" % BOARD_ERRORS[-1]}))
                return 1
            names = sorted({_norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict) and str(q.get("train") or "").strip()})
            res = {"trains": [{"train": t, "steps": len(train_steps(posts, t)),
                               "open": sum(1 for _, q in train_steps(posts, t) if (not _state.is_closed(q))),
                               "goal": (train_record(posts, t) or {}).get("goal") or "",
                               "status": (train_record(posts, t) or {}).get("status") or "open (no record)"} for t in names]}
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1 if res.get("error") else 0
    if a.cmd == "capacity":
        d = _device()
        if d is None:
            print("no .kit/device.py: reinstall the kit", file=sys.stderr)
            return 2
        return d.main((["--gate"] if a.gate else []) + (["--json"] if a.json else []))
    if a.cmd == "train":
        lv, only = ("full", a.full) if a.full else ("sections", a.sections) if a.sections is not None else ("brief", ())
        print(train_context(m, a.target, zoom=a.zoom, db_path=a.db, as_json=a.as_json, level=lv, only=only,
                            me=_own_step()[0] or None), end="")
        return 0
    if a.cmd == "receive":
        try:
            res = receive(m, url=a.board_url, branch=a.branch, token=a.token)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except Conflict as e:
            print("receive conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "publish":
        try:
            res = publish(m, url=a.board_url, db_path=a.db, branch=a.branch, token=a.token, at=a.at)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except Conflict as e:
            print("publish conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "welcome":
        if a.post:
            res = post_welcome(
                runtime=a.runtime, url=a.board_url, token=a.token, project=a.project,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk, at=a.at,
            )
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(render_welcome(
                runtime=a.runtime, project=a.project, board_url=a.board_url,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk,
            ), end="")
        return 0
    if a.cmd == "diff":
        ds = diff(m, a.dump, a.window)
        for kind, coll, i, k in ds:
            print("%s %s %s%s" % (kind, coll, i, (" ." + k) if k else ""))
        print("%d differences (%d races)" % (len(ds), sum("race" in d[0] for d in ds)))
        return 1 if ds else 0
    print({"post": lambda: post(m, a.id, a.head), "open": lambda: open_(m, a.since), "since": lambda: since(m, a.t),
           "session": lambda: session(m, a.post), "reads": lambda: "\n".join(reads(m, a.at))}[a.cmd]())
    return 0
