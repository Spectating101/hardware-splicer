# Hands-off build: a 12 L herb reservoir controller

One plain request (`request.txt`), read by Gemini Helium and designed by Gemini Helium (account skip) through HS's tools, 22 December 2026. Nobody edited the design.

- Made: a 56-part, two-layer board with Gerbers (`design/boards/`), firmware, a printable rail bracket, a wiring guide, a test procedure and a parts list of NT$1,392 against a budget of NT$2,500.
- Judged by `acceptance.py` on this machine: passes (`acceptance.json`). Firmware in simulation: 7 of 7 runs, including a dry bucket and level switches stuck reading low. Board: 0 KiCad DRC errors, 0 ERC errors, 0 unconnected.
- 10 turns, 2 submissions, 52 minutes.

HS itself first marked this design as failing, wrongly. The suite ran on a borrowed machine without KiCad, and the gate judged a board left over from the designer's third turn, which did have three parts too close to mounting holes; the designer had found and fixed those by its fifth turn and said so in `design_notes.md`. Both HS faults are fixed. The leftover folder (`copper/`) was removed before the verdict above; nothing else was changed.

Nothing here was built, wired or measured. The electrical and mechanical figures have had no second reader.
