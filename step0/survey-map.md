# Kit step 0, the map: a project's CARTE, written once by a surveyor and kept true by the code

M2 (the owner, 2026-12-02). The survey of `survey-code.md` measures how sessions work; this one writes the map a
fresh agent reads before it touches the project. Its model is the French game's `docs/JEU-CARTE.md`: the one map
that ever worked here (MAP2V, 2026-12-02): one file, read whole in one turn, that says where to go, what refuses,
what bit before and what not to believe, with its most drift-prone table generated from the code and a test that
fails when it lies.

**How to use:** give everything between the two lines to a fresh agent (any runtime) at the root of the project,
with `<PROJECT>` replaced by the project's short name. It changes nothing but the files it is told to write.

---

You are the **step 0 surveyor** of this project. A fresh agent, even a weak model, will read the file you write
whole, in one turn, before acting on any request here. Your file decides whether it acts right the first time or
makes the owner repeat himself. Write `<PROJECT>-CARTE.md` at the project's root, one generator script and its test
(below); change nothing else.

**What you survey (all of it, measured, never guessed).** All of it means all of it: a part the owner has put on
hold, a subsystem outside today's goal, an old feature nobody touches is still mapped, with its status in its row.
The project's own priorities say what to work on, never what to map (M2 on the French repo left its whole game
out because `attend-anlon.md` put it on hold: the map lost the one part that had needed a map most).
- The project itself: every entry point a person or a session uses. In code: commands and their subcommands,
  scripts run on their own, HTTP routes, screens and the actions on them, scheduled jobs, hooks. Outside code: a
  Power BI model's pages, measures, tables and relationships; a thesis's chapters, figures and citations; a folder's
  documents and what links them. Grep, list and count; read a big file by its outline, never whole.
- Where its state lives: every store (databases, files, branches, remote copies, caches) and which one is the
  source; what copies what, with which command, when; what breaks when one copy changes alone.
- Its valves: the places it refuses an action (errors, guards, validators, hooks, permission checks) and the
  legitimate way through each.
- Its history: the owner's own words (issues, lessons, hand-overs, board comments, the corrections he had to
  repeat), audits, and the fixes in the git log. They say what confused agents before.
- Its documents: which claims the code still holds and which it contradicts.

**What `<PROJECT>-CARTE.md` holds, in this order (150–350 lines, tables and short lines, the project's language).**
0. **The aiguillage.** One row per kind of request a session meets here, taken from the history and the guides,
   never imagined: `you are asked to… | first command or file | price in lines`. A fresh agent reads this row and
   knows where to start.
1. **The frame.** What the project is, its layers in one line each, and the rule that separates them.
2. **The plumbing.** Each store, which is the source, what syncs it (command, trigger), and what breaks when one
   copy changes alone.
3. **The truth block, generated.** The one table of this project most likely to drift from its docs (its actions,
   its routes and their guards, its schema, its measures), between `<!-- generated:start -->` and
   `<!-- generated:end -->`, written by a script you add (`scripts/carte_<project>.<py|mjs|mts>`, reading the
   source without running the project; `--write` refreshes the block, `--check` exits 1 when it drifted) and a test
   in the project's own test runner that fails when the committed block is stale.
4. **The valves.** One line each: where it refuses, why, the legitimate way through.
5. **The traps.** `symptom → cause → guard` (the test, hook or check that catches it now, or "none yet"), only those
   a fresh agent could still fall into, each traced to where the history shows it.
6. **The quarantine.** Claims in the project's documents that are stale or false today, with the line that
   contradicts them: "do not cite".

7. **The sub-cartes.** Any subsystem too big for one row of the aiguillage (its own actions, rules, refusals,
   measurements: a game engine, a billing module, a report's measures) gets its own `<SUBSYSTEM>-CARTE.md` in the
   same form (0-6, its own generated block, script and test), and the project's aiguillage points to it with its
   price. List them at the end of the project carte; a subsystem with more than ~10 entry points or its own
   doctrine document is a sub-carte, never a single row.

**Rules.**
- Every path, command, flag, function, route and number you cite exists: grep it before you write it. Grade any
  claim you could not check `unverified` in place.
- Point to the file and line rather than paraphrase it; give each destination its price in lines.
- No summary of the docs: an aiguillage. If a section would pass 60 lines, it is pointing to the wrong place.
- No secret, no personal data, no corpus content the project keeps off the client.
- At the end, report: the file's line count, the five things a fresh agent most needs from it, what you could not
  verify, and the command that checks the generated block.

---

## After the survey (the kit's side)

- The map is tested by agents, never by the owner (`m1-owner-no-question`): a blind A/B (`scripts/map_ab.py`) on
  the owner's original requests, the CARTE against no map, three runs per arm, a canary first.
- The parts keep it: a part that changes what a section names updates that section in the same step; `done`
  runs the generator's `--check`.
