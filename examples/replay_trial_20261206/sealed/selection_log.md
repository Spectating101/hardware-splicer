# Selection log (sealed; do not show to the blind agent)

Date: 2026-12-06. Four cases kept, 30+ candidates examined. Case IDs were assigned in the order I finished checking numbers, not in order of difficulty.

## Access limits that shaped the pool
- Printables, MakerWorld, MyMiniFactory and Thingiverse all returned HTTP 403 (Cloudflare) to WebFetch and curl. I did not try to get around that. So every Printables/Thingiverse-style candidate the brief names was unreadable and had to be dropped or never opened. This biases the pool toward GitHub, Hackaday.io and blogs.
- GitHub code search hit a rate limit partway through; Noctua's site returned HTTP 429 (so Noctua pages cited in the intake files were not re-verified by me; the Wikipedia fan-size table was verified).

## Order of work
1. Web searches (Printables/Hackaday/OpenBot/vacuum wheel) -> candidate names from snippets.
2. Tried fetching the Printables models: all blocked.
3. Moved to GitHub (gh API repo and code search), Hackaday and blogs.
4. Found kpreid, then aartrost, then SightSense, then kailingma, in that order; checked numbers for each; wrote files.

## Did I read an outcome before deciding to keep a case? Yes, for all four.
Rule 1 was only partly achievable: on GitHub the first thing a fetch returns is the README, which usually contains the outcome. What I can say about each:
- case01 (kpreid duct adapters): chosen from the repo title/description and file list ("4 in duct and 120 mm fan adapters"). I then read the README in full before deciding; it contains the author's remarks (4-inch ducts vary; a different part, the edge clamp, 'needs work'). The commit list had no fix narrative for the fan-to-duct part. Kept as the 'simply worked' case; I did not choose it because it looked easy or hard for the tool.
- case02 (RTX 5080 fan plate): found by a repository search for 'gpu fan adapter'. Title and one-commit history only at first. I read README and code afterwards; the correction hints (RAIL_STRETCH, shrink scale) are in code comments. Kept because numbers were measured and published and a photo of the finished build exists.
- case03 (SightSense wheel adapter): chosen from its revision history ('Revise the wheel adapter after the first test print', commits 013b0be..d405159), which matches rule 1's 'first version did not fit, later fix'. I then read the README with the problem statement; the final v5 fix is unprinted. Kept despite weak fit to the brief (see below).
- case04 (Supermicro 40 mm fan swap): chosen from its title and the search-engine snippet ('printed adapter... lots of cable surgery'). I then read the README including the 'Result' section (failure). Kept partly because it is the only wiring-heavy candidate with published numbers; selection bias toward 'failed build' is possible and should be assumed.

## Kept
| id | source | why kept | weaknesses |
|---|---|---|---|
| case01 | github.com/kpreid/3dp-duct-and-fan-fittings (CC BY 4.0) | complete OpenSCAD numbers; standard 105 mm fan pitch; real use of a commodity 4 in duct | no photos or makes; outcome only by author statement; second 'part' is a round duct, not a hole pattern |
| case02 | github.com/aartrost/RTX-5080-Gaming-OC-Noctua-fan-mod (CC BY 4.0 / MIT) | measured heatsink rail data, fan pitches, harness pinout, photo of finished build, documented corrections in code | single commit; likely AI-assisted design; failure story reconstructed from comments |
| case03 | github.com/ConnorSawaya/SightSense hardware/wheel-adapter (no licence) | documented first-print failure, dimensions table, source table with basis for every number | no licence; D-shaft/hex interface, not a bolt-hole pattern; v5 fix unprinted; shaft numbers from a seller drawing |
| case04 | github.com/kailingma/supermicro-40mm-fan-swap (AGPL-3.0) | real salvaged PSU, printed spacer, wiring with documented failure | adapter numbers only from STEP text; PSU side unpublished; failure cause unresolved |

## Dropped or not pursued (candidate: reason)
1. Printables 731577 low-profile 92 to 80 mm fan adapter (V1/V2 noted in search snippet): site blocked (403); numbers unreadable.
2. Printables 191451 / 191452 super-thin 120-92 / 92-80 reductions: blocked, not opened.
3. Printables 66721 92 mm to 60 mm adapter for an enclosure: blocked.
4. Printables 65433 fan adapter for Freezer 7 Pro cooler: blocked.
5. Printables 701764 NEMA 17 in place of NEMA 23 adapter plate: blocked.
6. Printables 1130209 / 969465 5.25 in bay to 120/92/80 mm fan adapters: blocked, not opened.
7. Printables 166805 hoverboard-motor longboard mount; MakerWorld 48700 (fan mount, 'v2 corrected hole placement' per snippet); MakerWorld 2919889; MyMiniFactory 54968 (fan size conversion adapters): all blocked.
8. Thingiverse (any): blocked.
9. Hackaday.io 4197 log 14871 (NEMA 17 plate rotated 45 degrees on a NEMA 23 pattern): has a real fix story but publishes no dimensions beyond the NEMA standards and a 45 degree rotation.
10. Hackaday.io 9072 OpenADR vacuum module log: no hole/dimension data.
11. Hackaday.io 182660 solder fume fan (Noctua NF-A14): no pattern or dimension numbers; no licence.
12. Hackaday.io 27855 stepper motor bracket: no numbers on page; file on Thingiverse.
13. Hackaday.io 4335 ATX bench PSU v1 log: no faceplate or hole dimensions.
14. Hackaday.io 170932 / gearsincorg Hoverboards-for-Assistive-Devices (MIT repo): real revision history (1st gen angle brackets, 2nd gen sandwich plates, 'bolt spacing didn't match the caster spacing'), but neither the hoverboard hole pattern nor the stander caster spacing is published as numbers; they exist only inside DXF/Inventor files I did not open (no code written), so rule 2 fails.
15. element14 Platypus Bot (robot-vacuum wheel mount STL): fetch timed out; not read.
16. softsolder.com 'PolyDryer: Noctua Fan Upgrade' (printed NF-A4x10 adapter, 3 to 4 wire fan wiring): no numbers on the page; licence not stated.
17. softsolder.com 'Kenmore 158: NEMA 23 Motor Adapter': OpenSCAD values (58.0 mm base, 47.2 mm pitch, 4.0 mm plate, 7.0 mm shaft hole) are shown, NEMA 23 pitch is standard, but the sewing-machine-side pattern is unpublished and no licence is stated.
18. matt8227/FanAdapter, furui/case_fan_center_mount, bkw777/fan_adapter_generator: generic generators or one-day repos with no documented real build; not pursued further.
19. aBrainDump/Prusa-i3-Rework-Extruder-Additional-Fan-Mounts-Customizable (CC0, 2014, two commits): thin README (15 mm centre-to-centre stated), no revision history or outcome; not opened beyond the file list.
20. magkopian/prusa-mk3-24v-dual-fan-adapter: appeared in a repo search; web search could not confirm it; not opened.
21. OpenBot (isl-org/OpenBot body/rtr, body/rc_truck, body/diy, phone_mount): publishes STL/STEP only, no hole-pattern numbers in the docs; I did not extract geometry from CAD files.
22. makerspet/oomwoo-cad, makerspet_loki/snoopy/mini/fido (Apache-2.0): rich commit histories but no published mount hole numbers for a specific adapter; the LiDAR adapter PCBs live in other repos; not pursued.
23. Woz4tetra/auto-battlebot docs/hardware/zed_box_mini_mount.md: detailed numbers but the part is AI-generated CAD with no physical outcome and no licence stated.
24. chungddong/NUBI hoverboard hub-motor mount (MIT): design only, axle dimensions listed but nothing built.
25. Seeed-Projects/reBot-DevArm camera mounts: STEP only, README gives no hole numbers.
26. adrienbrault/cmp-170hx-duct (fan duct onto two GPU card ends; real failure, 'A30's 1.2 mm collar broke off', fixed in V31/A31): licence MIT but the repo itself says several key dimensions are photo estimates (+-10 %, unmeasured); rule 2 forbids estimated numbers.
27. AnotherMike-exe/Sliger-CX3702-Fan-Mod (CC BY 4.0, triple 120 mm front panel adapter with photos): README gives no dimensions, only STEP/3dm files.
28. ArterioRodrigues/psu-bench-power-supply (no licence) and kushalgollen/DIY-Benchtop-Power-Supply-Unit (MIT): ATX PSU bench supplies with printed panels, but no dimensions published.
29. thrutheframe/Tiki3 issue 1 (Red Lizard adapter hole 4.4 to 4.2 mm): a real fix but no hole pattern or dimension set for the mount.
30. ioquatix/zonestar-p802q-fan-duct (MIT): photos and history, numbers only inside SCAD, Zonestar fan-mount pattern unpublished.
31. abarriuso/igneus-v2-et4-4010-led: real photo, revision history, SCAD numbers; licence CC BY-NC-SA 4.0 is not on the owner's reusable list.
32. Madarakante/nema17-mounting-bracket, sanshraychoudhary-hue/Dell-E7440_CPU_swap-on-duct, mrNiceRaider/klipper-tv-mount: design-only or no numbers, no build outcome.
33. VoronDesign/VoronUsers mods (chri.kai.in Exhaust_Adapter_100mm, hergtoler exhaust_120mm_duct, Ferdi360 backplates, maximilian-foerg double 60 mm mount): GPL-3.0; READMEs have BOMs and photos but no hole or adapter dimensions.
34. LuSeKa/HoverBot, psxio/striper-robot, wtyler2505/ProtoPulse: surfaced in searches; firmware or notes only, not examined for mount geometry.

## Main reasons for dropping
- Platform blocking (about 12 candidates unreadable).
- Dimensions not published as numbers (only CAD binaries or images).
- Numbers were estimates from photos.
- No physical build or outcome.
- Licence outside the owner's list (NC-SA) or none.

## Things I could not verify
- That kpreid's adapter was ever printed and fitted a real duct.
- Noctua spec pages (HTTP 429); the Noctua CAD values the RTX builder cites.
- The JGY-370 outline drawing used by the SightSense builder.
- STEP-derived dimensions of the kailingma spacer (read as text, no viewer).
- Whether the commit-message AI co-author trailers in case02 and case03 mean the failures or fixes were model-asserted rather than observed.

## Notes on method
- No code was written for the test set. For case04 I read STEP text with grep/awk to get circle radii and points; for case02 I viewed two README images. Downloaded files sit in the scratchpad (dl_rtx, dl_sm), outside the git repository. I did not touch any git repository (cloning was not used; GitHub was read through the API).
- Intake files contain only measured or datasheet numbers that the builder had before designing. In case02 the measured rail data are included as the builder stated them; the 0.5 mm lengthwise correction found later is not in the intake and the unknown_at_start list does not single it out.
