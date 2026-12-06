# Brief for the v0.5 mockup: Blueprint as a floor plan

Replace the treemap page and the Domain Health page with one Blueprint page.

Rooms
- One room per domain. Use these 14, sized by total lines (data from .board/map/modules, 2026-12-06):
  test-runner 54k, part-lifecycle 50k, memory 49k, hooks-guards 48k, board-store 47k, landing 45k,
  artifact-board 42k, orchestrator 28k, git-merge 22k, map 21k, install-config 7k, board-ui 6k,
  guides 0.6k, comments-clerk 0.1k.
- Stack the rooms in layers, bottom to top: common, platform/state, board_store, landing/memory, cli/hooks.
- Border: solid when the room's work mostly strengthens it, hatched when it's mostly repairs.
  This replaces Domain Health.

Pipes
- Show 4 to 6 lines between rooms, always visible: green when a check guards the pipe, orange when none does (a leak).
- Example: landing -> board-store "writes", guarded.

Job pins
- One dot in the room for each Job working there.

Toggle
- Today: scripts/kit.py is one block that cuts across 9 of the 14 rooms.
- After split: each room is whole, with no shared block.

Press a room
- It opens the room: its files, its pipes with the check on each, and its Jobs.

Phone
- Show the layers as stacked bands and the rooms as rows inside them.
  Pipes become "-> room" chips on each row.
