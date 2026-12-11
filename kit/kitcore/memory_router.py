"""kitcore.memory_router: one lookup answers where a thing is saved (`kit.py where "<the thing>"`, CT1).

The memory skill's table "What lives where" said it in prose, and sessions still saved a rule in a post or a step's state
in memory. Here it is one ordered list of questions, the first yes wins: a rule that holds for every future session and
has a check goes to the ledger; about the owner, to his preferences; where a step stands, to its post; and so on. The
skill's table is checked against this list (tests/test_ct1_carte_traces.py), so the two never drift.
"""
import re

# (id, the question, where it is saved, the command that saves it, the words that say it)
ROUTES = (
    # the owner, 2026-12-11: "logs workflow, url, sources, basically anything and everything that an agent would need from
    # the outside of git to reproduce the workflow ... like for my friend that builds Power BI apps": asked first
    ("outside", "Does it reach outside git: a URL, a connector, an app (Power BI), an account, a tool, a manual step?",
     "the workflow (<memory dir>/workflow.md), with its check",
     "kit.py carte add --id <id> --kind external-service --check '{\"exists\": ...}' (a manual step: --check "
     "'{\"probe\": \"<what to open and see>\"}')",
     "url urls http https link site connector app apps power bi dashboard account login manual browser runner tool tools "
     "device machine limit quota install service api outside source sources"),
    # the owner, 2026-12-11: "You've put in rule ledger what belongs in post context... not the first time" (R35 the
    # first, 2026-12-10): his idea or design for one job is that job's context, asked before the ledger's question
    ("context", "Is it the owner's idea, design or context for a job (what to build or how)?",
     "a context comment on that job's post",
     "board_cli.py reply <post> --text \"Context from the owner (chat, <date>), for this job's intent, not a rule: <his words>\"",
     "idea ideas design designs context job jobs build built feature features intent layout look approach how plan "
     "screen page mockup"),
    ("rule", "Does it hold for every future session, with a check?", "the ledger (<memory dir>/ledger.md)",
     "kit.py ledger observe|decide, or kit.py lesson add <id> ... --check <test|hook|code|refusal>",
     "rule always never every session lesson mistake must check enforce guard decision principle"),
    ("preference", "Is it about the owner: how he wants things?", "his preferences (<memory dir>/preferences.md)",
     "a `- <how he wants it>` line in <memory dir>/preferences.md, committed",
     "prefers preference likes wants taste style owner"),
    ("step", "Is it where a step stands, its result or what is next?", "its board post",
     "kit.py sub <post> <piece> --status ...; kit.py form <post>; kit.py checkpoint <post>",
     "status progress done result next piece step stands handoff verdict"),
    ("question", "Does it wait on the owner?", "a question post (with its default)",
     "kit.py ask --needs ...", "question ask decide choose approve waits wait answer"),
    ("issue", "Is it a defect found and not fixed now?", "a board post, kind issue, status open",
     "a post with kind \"issue\", status \"open\", then \"closed (<commit>)\"", "bug defect broken issue fails failing error found fix fixed"),
    ("chat", "Is it a decision the owner gave in chat?", "a comment on the post it concerns (or _orchestrator)",
     "board_cli.py reply / a comment with his words and the date", "said told chat decided message comment"),
    ("timer", "Is it one of the orchestrator's open timers?", "<memory dir>/state/orchestrator.md",
     "a line in <memory dir>/state/orchestrator.md", "timer wake remind later schedule cron"),
    ("code", "Is it something sessions run or build from: code, the kit, a prompt, a report?", "git (a commit, pushed)",
     "git commit and push (docs/prompts/ for prompts, docs/ for reports)", "code script prompt report doc file test commit"),
)


def _words(text):
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def where(text):
    """The route for a thing described in words: the first route (in order) with the most of its words in the text;
    None when no word matches (then the questions are asked in order)."""
    got = _words(text)
    best, score = None, 0
    for r in ROUTES:
        n = len(got & set(r[4].split()))
        if n > score:
            best, score = r, n
    return best


def render(route=None):
    """The answer: one route, or the questions in order when none matched."""
    if route:
        rid, q, place, how, _ = route
        return "saved in: %s\nhow: %s\n(%s: %s)" % (place, how, rid, q)
    out = ["Ask in order; the first yes says where it is saved:"]
    out += ["%d. %s -> %s (%s)" % (i + 1, q, place, how) for i, (_, q, place, how, _) in enumerate(ROUTES)]
    return "\n".join(out)


def where_cmd(a):
    """`kit.py where ["<the thing>"]`: where it is saved; without words, every question in order. Exit 1: no route."""
    text = " ".join(getattr(a, "words", None) or [])
    if not text.strip():
        print(render())
        return 0
    r = where(text)
    print(render(r) if r else "no route matched those words.\n" + render())
    return 0 if r else 1
