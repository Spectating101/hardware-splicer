import sys, time, json
from pathlib import Path
from hardware_splicer import machine_agent_loop as al
Q=("This design passed HS's simulated checks of what the brief's function section lists. Find what those checks miss. "
   "Do not run code and do not total the parts list. Work through these four passes in order and show the working for each item, one line each:\n"
   "PASS 1, every switch, sensor contact and button: (a) its state at rest and when actuated, from how the assembly notes mount it; "
   "(b) which contact is wired (NO or NC) and where the pull-up or pull-down goes; (c) the logic level that gives the firmware pin in each state; "
   "(d) what the firmware does at that level, quoting the line. Say MATCH or CONTRADICTION.\n"
   "PASS 2, every number the design derives (power, heat, current, mass, time): recompute it from the design's own inputs and give your figure beside its figure. Say AGREES or DIFFERS.\n"
   "PASS 3, every pair of parts that must physically fit (heater on vessel, guard on fan, part in enclosure): both sets of dimensions and FITS or DOES NOT FIT.\n"
   "PASS 4, every behaviour the client's request asks for: the firmware line that does it, or ABSENT.\n"
   "Only a CONTRADICTION, DIFFERS that crosses a limit, DOES NOT FIT or ABSENT counts as blocking.")
out=Path(sys.argv[1]); J=Path("docs/status/generated/hands-off-heaters-20261221/jobs")
for j in sys.argv[2:]:
    if (out/f"{j}.txt").exists(): continue
    t=time.time(); text=al.browser_judge("neon")(J/j, Q)
    (out/f"{j}.txt").write_text(text)
    print(j, round(time.time()-t), "s blocking", al.blocking_count(text), len(text), flush=True)
print("JUDGE DONE")
