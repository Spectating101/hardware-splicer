# 3D model libraries: what HS may use

Read on 22 December 2026 from each source's own pages; the same facts are in `src/hardware_splicer/data/model_sources.json`, which
the tool reads. This is HS's reading of the terms, not legal advice.

* **use**: HS may search it and take files.
* **link only**: a person opens it; HS gives a search link and downloads nothing.
* **leave alone**: of no use to HS, or not allowed for paid work.

| Source | What it holds | May a program search and download it? | Licence | Paid work | Passing it on | Verdict | Read at |
|---|---|---|---|---|---|---|---|
| FreeCAD-library | About 2,900 STEP files: fasteners, bearings, profiles, motors, connectors, boards (STEP, FCStd, STL) | Yes, a public repository | CC-BY 3.0 for every part (LICENSE-Assets); six folders carry a licence file of their own | Yes, with credit | Yes, with credit | **use** | [1](https://github.com/FreeCAD/FreeCAD-library/blob/master/LICENSE-Assets); read in full or in the part that matters |
| step.parts | 16,847 common bought parts: fasteners, extrusion, belts, pulleys and clamps, bearings, connectors, boards, motors (STEP) | Yes, a documented public API made for programs, with a SHA-256 for each file; no key. Its robots.txt bars training crawlers, which HS is not. | Its own files MIT; the rest from KiCad (CC-BY-SA 4.0), FreeCAD-library (CC-BY 3.0), SparkFun (CC-BY or CC-BY-SA 4.0) and Adafruit (MIT). Most records no longer say which, so HS treats those as CC-BY-SA | Yes | Yes, with credit; share-alike where it applies | **use** | [1](https://github.com/earthtojake/step.parts/blob/main/THIRD_PARTY_NOTICES.md), [2](https://github.com/earthtojake/step.parts/blob/main/skills/step-parts/references/step-parts-api.md), [3](https://api.step.parts/robots.txt); read in full or in the part that matters |
| KiCad packages3D | Connectors, switches, modules and other electronic parts (STEP) | Yes, a public repository and GitLab's API | CC-BY-SA 4.0; KiCad waives share-alike and credit for designs made with it | Yes | Yes; a collection of the models stays CC-BY-SA | **use** | [1](https://www.kicad.org/libraries/license/); read in full or in the part that matters |
| BOSL2 | Hinges, living hinges, snap pins, rabbit clips, dovetails, knurls, gears, threads (OpenSCAD) | Yes, a public repository | BSD-2-Clause | Yes, with its notice | Yes, with its notice | **use** | [1](https://github.com/BelfrySCAD/BOSL2/blob/master/LICENSE); read in full or in the part that matters |
| cq_warehouse | Screws, nuts, washers, heat-set inserts with their holes, bearings, threads, sprockets, chain (CadQuery (STEP)) | Yes, a public repository | Apache-2.0 | Yes, with its notice | Yes, with its notice | **use** | [1](https://github.com/gumyr/cq_warehouse/blob/main/LICENSE); read in full or in the part that matters |
| bd_warehouse | As cq_warehouse, and gears, O-rings, retaining rings, keys, flanges, OpenBuilds rail (build123d (STEP)) | Yes, a public repository and PyPI | Apache-2.0 | Yes, with its notice | Yes, with its notice | **use** | [1](https://github.com/build123d/bd_warehouse/blob/main/LICENSE); read in full or in the part that matters |
| Gridfinity generators | Parametric storage boxes and baseplates (CadQuery (cq-gridfinity) and OpenSCAD) | Yes, public repositories | MIT for cq-gridfinity and gridfinity-rebuilt-openscad; GPL-3.0 for gridfinity_extended | Yes | Yes, with the notice | **use** | [1](https://github.com/michaelgale/cq-gridfinity/blob/main/LICENSE), [2](https://github.com/kennetek/gridfinity-rebuilt-openscad/blob/main/LICENSE); read in full or in the part that matters |
| Voron and other open machine CAD | Whole 3D printers and thousands of community parts: brackets, belt clamps, ducts, hinges (STEP and STL) | Yes, public repositories | GPL-3.0 for Voron-0, Voron-2, Voron-Hardware and VoronUsers; Voron-Trident states none; LumenPnP CERN-OHL-W for its CAD | Yes, but a changed copy stays under the same licence | Yes, under the same licence | **use** | [1](https://github.com/VoronDesign/Voron-0/blob/Voron0.2r1/LICENSE), [2](https://github.com/VoronDesign/VoronUsers), [3](https://github.com/opulo-inc/lumenpnp/blob/main/LICENSE); read in full or in the part that matters |
| Framework, Adafruit and SparkFun CAD | Makers' own CAD of their boards, modules, a laptop and its hinges (STEP, Fusion, STL) | Yes, public repositories | Framework CC-BY 4.0, Adafruit MIT, SparkFun CC-BY-SA 4.0 | Yes | Yes, with credit; SparkFun's under the same licence | **use** | [1](https://github.com/FrameworkComputer/Framework-Laptop-13), [2](https://github.com/adafruit/Adafruit_CAD_Parts/blob/main/LICENSE), [3](https://github.com/sparkfun/3D_Models/blob/master/LICENSE.md); read in full or in the part that matters |
| All other GitHub repositories | CAD kept beside open hardware projects (STEP, STL, SCAD) | Yes, GitHub's API, ten code searches a minute | Per repository; many are GPL and many state none | Depends on the repository | Depends on the repository | **use** | [1](https://docs.github.com/en/rest/search/search); the API's documented limit; each licence is read when a file is taken |
| Printables | Millions of printable models by hobbyists and makers (STL and 3MF mostly, some STEP and SCAD) | No official API was found. Its terms allow use only in the usual manner; robots.txt allows reading pages. The general Prusa terms they refer to could not be opened, so the rule on programs is unclear. | Per model, chosen by its author: Creative Commons, GNU, BSD, Apache, CERN-OHL, a Standard Digital File License and others | Depends on the model | Depends on the model | **link only** | [1](https://www.prusa3d.com/page/terms-of-service-of-printables-com_231249/), [2](https://www.printables.com/robots.txt); read in full or in the part that matters |
| Thingiverse | The oldest large collection of printable models (STL mostly, some SCAD) | An official API exists (api.thingiverse.com) and answers only with a registered app's token. Download addresses are closed in robots.txt. The terms page is drawn by a script and held no text HS could read, so its rule on programs is unclear. | Per model, usually Creative Commons | Depends on the model | Depends on the model | **link only** | [1](https://www.thingiverse.com/legal), [2](https://www.thingiverse.com/robots.txt), [3](https://api.thingiverse.com/); the terms could not be read; robots.txt and the API's refusal without a token were |
| GrabCAD Library | Engineers' CAD, much of it copies of catalogue parts (STEP, SolidWorks, IGES and others) | No. Its terms bar bots, crawlers and scrapers. | Site terms: a member's own benefit and non-commercial, internal use | No, unless the author agrees | No | **link only** | [1](https://grabcad.com/terms), [2](https://help.grabcad.com/article/246-how-can-models-be-used-and-shared); only an excerpt was read, through a web search; the site turns away HS's plain client |
| MakerWorld | Bambu Lab's printable models (3MF and STL) | No API was found, robots.txt closes its policy pages, and the site turned HS's client away. Its rule on programs is unclear. | Per model: Creative Commons or its own Standard Digital File License | Depends on the model; its own licence and paid memberships limit it | Depends on the model | **link only** | [1](https://makerworld.com/robots.txt), [2](https://makerworld.com/en/exclusive-model-policy); robots.txt was read; the terms could not be opened |
| Thangs | Printable models and a shape search across other sites (STL and 3MF mostly) | No. Its content policy prohibits automated scraping and bulk downloading. | Per model; authors keep full copyright | Only with that designer's commercial licence | Depends on the model | **link only** | [1](https://thangs.com/content/legal/content-policy/), [2](https://thangs.com/robots.txt); only an excerpt was read, through a web search; the site turns away HS's plain client |
| Onshape public documents | Parametric CAD made in Onshape (Parametric; exports STEP) | The terms bar robots and scrapers. The documented API needs an account's key and has a yearly limit of calls. HS uses no accounts. | Documents of free-plan users made since 7 August 2018 may be used, changed and sold by anyone who opens them. Others may carry a LICENSE tab that holds back more. | Yes for those documents | Yes for those documents | **link only** | [1](https://www.onshape.com/en/legal/terms-of-use), [2](https://onshape-public.github.io/docs/auth/limits/); read in full or in the part that matters |
| NIH 3D | Molecules, anatomy, lab and protective equipment (STL, GLB, X3D) | Visitors may browse and download; no API is documented and no rule on programs was found | Per entry, from public domain to restrictive | Depends on the entry | Depends on the entry | **link only** | [1](https://3d.nih.gov/terms), [2](https://3d.nih.gov/faqs); read in full or in the part that matters |
| MISUMI | Configurable machine parts (STEP and many others) | No: a login is needed and getting data in bulk is prohibited | MISUMI's CAD terms: only for use of its products in your design; no changing it, no passing it to others | Only to design with MISUMI's parts | No | **link only** | [1](https://us.misumi-ec.com/service/info/terms/); read in full or in the part that matters |
| McMaster-Carr | Over 700,000 catalogue parts, most with CAD (STEP and others) | The product API is for approved customers with a certificate, and limited. The site's content may not be used to train AI. | Its own terms limit what the CAD models may be used for | Only as its terms permit; the exact words could not be read | Not without permission | **link only** | [1](https://www.mcmaster.com/help/api/), [2](https://www.mcmaster.com/robots.txt), [3](https://www.mcmaster.com/termsandconditions); the API page and robots.txt were read; the terms page is drawn by a script and was seen only as a search excerpt |
| igus | Plastic bearings, cable chains, linear guides (STEP and others) | No API was found. No terms for the CAD files were found. | Unclear | Unclear | Unclear | **link only** | [1](https://www.igus.com/robots.txt); robots.txt was read; no terms for the CAD were found |
| Apple accessory design guidelines | Dimensional drawings with keep-out zones for every current iPhone, iPad, Watch and AirPods; rules for cases (PDF) | Pages and PDFs open without a login | Apple's: for information only, no licence given; whoever makes an accessory from it accepts Apple's conditions | Making an accessory from it means accepting those conditions | No | **link only** | [1](https://developer.apple.com/accessories/Accessory-Design-Guidelines.pdf), [2](https://developer.apple.com/accessories/dimensional-drawings/); read in full or in the part that matters |
| Google Pixel accessory guidelines | Device data for accessory makers (Not public for phones; 2D drawings for the Fitbit Air band are) | No public phone drawings were found: Made for Google gives them to partners | Partner programme | Through the programme | No | **link only** | [1](https://get.google.com/madefor/), [2](https://store.google.com/us/magazine/google-fitbit-air-custom-bands); read in full or in the part that matters |
| BOLTS | Tables and generators for standard parts (OpenSCAD and FreeCAD generators) | Yes, a public repository; last changed in 2023 | GPL-3.0 (parts of it LGPL) | Yes, but a changed copy stays GPL | Yes, under the same licence | **leave alone** | [1](https://github.com/boltsparts/BOLTS_archive), [2](https://github.com/boltsparts/boltsparts); read in full or in the part that matters |
| NopSCADlib | Parts and printed fittings for 3D printers and machines (OpenSCAD) | Yes, a public repository | GPL-3.0 | Yes, but a changed copy stays GPL | Yes, under the same licence | **leave alone** | [1](https://github.com/nophead/NopSCADlib/blob/master/COPYING); read in full or in the part that matters |
| Smithsonian 3D | Scans of museum objects (GLB, OBJ) | Its 3D API answers without a key; the terms page turned HS's client away | CC0 for items marked so; others need permission for commercial use | Yes for CC0 items | Yes for CC0 items | **leave alone** | [1](https://3d-api.si.edu/api-docs/), [2](https://www.si.edu/openaccess); only an excerpt was read, through a web search; the site turns away HS's plain client |
| Objaverse-XL | Over ten million 3D objects gathered from GitHub, Thingiverse, Sketchfab and others (Meshes) | Yes, on Hugging Face | ODC-By for the collection; each object has its own licence | Depends on the object | Depends on the object | **leave alone** | [1](https://huggingface.co/datasets/allenai/objaverse-xl); read in full or in the part that matters |
| ABC dataset | A million CAD models taken from Onshape (STEP and meshes, in blocks of thousands) | Yes, by block | Its page says the models belong to their creators and points to Onshape's terms | Unclear for any one model | Unclear for any one model | **leave alone** | [1](https://deep-geometry.github.io/abc-dataset/); read in full or in the part that matters |
| Fusion 360 Gallery dataset | Design histories of Fusion users' models (STEP, JSON, SMT) | Yes, a public download | Autodesk's own: non-commercial research only | No | Only parts of it, for non-commercial research | **leave alone** | [1](https://github.com/AutodeskAILab/Fusion360GalleryDataset/blob/master/LICENSE.md); read in full or in the part that matters |

## What a licence lets HS do

| Licence | `may` | What it means |
|---|---|---|
| MIT, Apache, BSD, CC0, CC-BY, CERN-OHL-P | `adapt` | Change it freely; keep the credit line and the licence notice |
| GPL, LGPL, CC-BY-SA, CERN-OHL-S and W, any ND | `use unchanged` | Keep it a separate file with its licence. A changed copy would have to carry the same licence, or may not be made; ask the owner first |
| Any NC, no licence, or one HS cannot read | `look only` | Read the page, copy nothing |

A repository's licence covers what its authors made. It does not free a file they took from McMaster-Carr, GrabCAD or another
supplier, so HS refuses files whose name or header says so. A file whose origin nobody recorded can still slip through.

## Using it

```bash
PYTHONPATH=src python -m hardware_splicer.model_library find "pump bracket | pump mount" --contents peristaltic
PYTHONPATH=src python -m hardware_splicer.model_library take "<id>" design/models --use adapt
$HARDWARE_SPLICER_TOOLS_DIR/cad-venv/bin/python -m hardware_splicer.model_library look design/models/<file>
```

A designer calls the same through `hs_model_search`. Every file taken has a `.source.json` beside it with the page, author, licence,
SHA-256 and the credit line, which must stand in the design's files. The first search of a repository reads its file list (kept a month);
GitHub allows ten code searches a minute, so a search with several names takes up to a minute or two the first time.

## Standard parts: what to install

Tested on 22 December 2026 with HS's CadQuery 2.8 environment, which was not changed. None is installed yet.

| Library | Command, in the CAD environment | What it gave |
|---|---|---|
| cq_warehouse | `pip install --no-deps git+https://github.com/gumyr/cq_warehouse@a57bb7a24762d367d66369f280a24c38a64e73dd` | M3 screw, M3 heat-set insert and its hole, clearance hole, 608 bearing, M20 thread, sprocket: all valid solids |
| cq_gears | `pip install --no-deps git+https://github.com/meadiode/cq_gears@e73874cf17a25447a99b1e7c22a4d5af38560e9c` | Spur, herringbone and bevel gears and a rack: all valid |
| cq-gridfinity | `pip install --no-deps cqkit cqgridfinity` (tested from its repository, not from PyPI) | A 2 x 1 x 3 box and a 2 x 2 baseplate: valid |

`bd_warehouse` 0.4.0 also works and is wider, but needs build123d and another version of the CAD kernel: about 810 MB, in an environment
of its own. Its real threads come out as many separate solids, where cq_warehouse gives one.

**No free CadQuery library was found for hinges, snap fits or knurls.** BOSL2 has all three; it needs the OpenSCAD program, was not run
here, and gives a mesh, not a STEP.

## Five live trials, 22 December 2026

Each was searched, taken where the licence allowed, opened in CadQuery and looked at. "Valid" means a closed solid with a positive
volume. Nothing was printed and no fit was tested.

| Wanted | Best found | Licence | Opened | Is it usable? |
|---|---|---|---|---|
| Phone fold hinge | Framework Laptop 13's right hinge, the maker's own CAD | CC-BY 4.0 | Valid, 7 solids, 45.8 x 28.1 x 21.1 mm | As the shape of a real friction hinge to design around, not to print. No phone hinge was found |
| Planter pump bracket | A strap mount for an RS-385 pump; an L bracket for a 29 mm motor | MIT, both | Valid, one solid each: 9.5 x 61 x 41.3 mm with a 27.3 mm bore, and 45 x 40 x 58.5 mm | **Yes**, for those pumps, and simple to change for another. The best of the five |
| Curtain belt clamp | A GT2 clamp with modelled teeth; a two-part clip for M3 | GPL-3.0; Apache-2.0 | Valid: 30 x 9 x 13 mm; 18 x 10.6 x 10 mm, two solids | **Yes** as a start. The one with teeth may only be used unchanged; the free one must be checked against the belt |
| Gamepad D-pad | SignalScout's cap; NucDeck's pad | MIT; CERN-OHL-S 2.0 | Valid, one solid each: 22 x 22 x 4.4 mm; 18.5 x 18.5 x 5.4 mm | **Yes**. The MIT cap can be changed to suit the switches |
| PC fan duct, 120 mm | Shrouds for one mini-computer and for pairs of small fans; two "120 mm ducts" on step.parts | MIT; CC-BY-SA 4.0 | Valid, but the two "ducts" are the same flat plate 2 mm thick | **No.** Draw it |

What the trials showed:

* A valid solid with the right name can still be an empty promise. The two fan ducts, two belt clamps, a fan grille, a motor bracket and a
  hinge opened from step.parts were plain plates or boxes. HS now ranks that kind low and marks it, and `look` says when a file is only a block.
* Most good machine parts on GitHub are GPL or state no licence. Expect "use unchanged" or "look only" more often than "adapt".
* HS errs on the strict side: it refused one MIT pump mount because the project's README calls itself non-commercial.
* The search goes by file name, so a good part with a poor name is missed.
