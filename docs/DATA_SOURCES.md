# Data sources for Hardware Splicer

This is a catalogue of where HS can get data, not the data itself. It lists sources for:

- the schematic review: part ratings, pin types and thresholds;
- reuse of existing designs;
- salvage: identifying a pulled part, cell data, repair records;
- mechanical fit: 3D models.

It was compiled on 10 December 2026 from a web research pass, then checked:

- **Link checks:** every source marked ✓ was checked: its link resolved, or its repository and licence were read directly. A 403 or 406 reply to a scripted request is a bot block on a live site and counts as resolving.
- **Access and terms columns:** these summarise each source's stated terms. Read the terms themselves before any automated use.
- **Never:** scrape a source whose terms forbid it, or store data where the terms say queries must be live.

**Columns:**

- **Access:** API, bulk download, web only, login, or paid.
- **Automated use:**
  - *allowed*: open licence or permitted API;
  - *own key*: an API used with the user's own free key, no stored database;
  - *restricted*: per-item downloads only, or terms limit storage;
  - *forbidden*: terms bar scraping or indexing;
  - *unknown*: not stated.

## 1. Electrical part data

Part data gives ratings and parameters for each part number: rated voltage, power and current, regulator output current, inductor Isat, supply range, lifecycle and datasheet links.

### Open or bulk

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ jlcparts (github.com/yaqwsx/jlcparts) | JLCPCB/LCSC catalogue with parsed parameters | ~500k parts | Bulk SQLite/JSON, updated daily | allowed | code MIT; data from LCSC/JLCPCB |
| ✓ Kitspace PartInfo (github.com/kitspace/partinfo) | Self-hosted GraphQL aggregator over distributor APIs | depends on keys | Self-hosted | inherits upstream terms | open source |

### Distributor APIs, used with the user's own key

| Source | Gives | Scale | Access | Automated use |
|---|---|---|---|---|
| Digi-Key Product Information API v4 (developer.digikey.com) | Normalised parameters, datasheet URLs, lifecycle | ~15M SKUs | Free developer account | own key; no redistributed database |
| Mouser Search API (mouser.com/api-hub) | Attributes, datasheets, lifecycle | ~6.8M | Free key, about 1k calls a day | own key; no aggregation or caching |
| Farnell / Newark / element14 API (partner.element14.com) | Parameters, datasheets | ~900k | Free key | own key; no derived databases |
| TME API (developers.tme.eu) | Parameters (GetParameters), datasheets | ~700k | Customer and developer account | own key |
| Arrow, Avnet, Future, RS, Rutronik24 | Parameters, stock, datasheets | millions | Web or partner API | restricted |
| LCSC / szlcsc / JLCPCB official API (api.jlcpcb.com) | Parameters, EasyEDA symbol links | ~500k+ | Approved account | restricted |
| Chip1Stop, Akizuki, DeviceMart, ICbanQ, HQEW, ICKEY | Regional catalogues (Japan, Korea, China) | various | Web, login | restricted or unknown |

### Paid aggregators

| Source | Gives | Access | Automated use |
|---|---|---|---|
| Octopart / Nexar (nexar.com) | Aggregated parameters across 280+ distributors, CAD links | GraphQL; free tier 100 matched parts, then paid | restricted (24-hour cache limit) |
| FindChips, Parts.io, TrustedParts, OEMsecrets | Price and stock aggregation, cross-references | Web or paid API | restricted |
| SiliconExpert, Z2Data | Lifecycle, cross-references, compliance | Enterprise, paid | restricted |
| Rochester Electronics | End-of-life and obsolete parts, archived datasheets | Web | restricted |

### Datasheet archives

These are useful for finding a datasheet once, by hand or per part. They are not for bulk indexing.

| Source | Gives | Automated use |
|---|---|---|
| AllDatasheet, DatasheetArchive, Datasheet4U, DataSheetCatalog, DatasheetCafe | PDF datasheets by part number | restricted or unknown |

## 2. Machine-readable manufacturer models

These carry per-pin electrical facts in a parseable form.

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ IBIS models; directory at ibis.org/models | Per pin: input thresholds (Vinl/Vinh), supply range, output type (open drain, 3-state), clamps (5 V tolerance) | tens of thousands of ICs | Per part from vendor pages, some behind a login | restricted (no bulk crawling) | open format ANSI/EIA-656; files per vendor |
| ✓ BSDL archive (bsdl.info) | Pin lists and port directions for JTAG parts | ~10k+ files | Web with captcha | restricted | unknown |
| XJTAG and Corelis BSDL resources | Vendor BSDL links | | Web | unknown | |
| ✓ STM32_open_pin_data (ST, BSD-3) | Per pin: type, 5 V-tolerant flags (FT/TT), boot and reset pins, alternate functions | 1,000+ MCU files | Git clone | allowed | BSD-3-Clause |
| Microchip device packs (packs.download.microchip.com) | ATDF/PIC XML: pinouts, VDD range | ~1,700 pack versions | Direct HTTPS download | allowed (check each pack's licence) | Microchip/Apache |
| ✓ modm-devices (github.com/modm-io/modm-devices) | Device XML (pins, peripherals) parsed from ST, Microchip and NXP | ~2,500 devices | Git clone | allowed | MPL-2.0 |
| ✓ cmsis-svd-data and ✓ Open-CMSIS-Pack | SVD register descriptions for Cortex-M parts | ~1,000+ SVD files | Git clone | allowed | Apache-2.0 / vendor |
| ✓ Espressif ESP-IDF | ESP32 GPIO matrix, strapping pins | ~10 SoC families | Git clone | allowed | Apache-2.0 |
| ✓ Nordic nrfx | nRF register definitions and pin maps | ~20 SoCs | Git clone | allowed | BSD-3-Clause |
| ✓ Raspberry Pi datasheets (datasheets.raspberrypi.com) | RP2040/RP2350 datasheets and design guides | | Download | allowed | per document |
| NXP MCUXpresso config data (mcuxpresso.nxp.com) | Pin and clock XML for i.MX, LPC, Kinetis | | Login | restricted | |
| SPICE models: TI, ADI/LTspice, Infineon, onsemi, Vishay, Würth, Murata SimSurfing, TDK, Wolfspeed | Behavioural models; MOSFET thresholds; regulator references | thousands | Per part, some with a login | restricted (free for design use, no redistribution) | proprietary |
| ✓ LTwiki (ltwiki.org) | Community LTspice models and documentation | | Web | allowed | unknown |
| ngspice (ngspice.sourceforge.io) | Open simulator and model examples | | Download | allowed | BSD |
| JEDEC digital datasheets (JEP30; edatasheets on GitHub, Apache-2.0) | JSON schema for ratings and operating conditions | schema only | Git / free registration | allowed (schema) | Apache-2.0 / JEDEC |

## 3. Symbol, footprint and 3D package libraries

These give pin numbers, names and electrical types, plus footprints.

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ KiCad symbols (gitlab.com/kicad/libraries/kicad-symbols). The GitHub copy is a stale KiCad 5 mirror | Pin types, datasheet links | ~15k+ symbols | Git | allowed | CC BY-SA 4.0 with design exception |
| ✓ KiCad footprints (gitlab.com/kicad/libraries/kicad-footprints) | IPC footprints | ~13k+ | Git | allowed | CC BY-SA 4.0 |
| ✓ LibrePCB libraries (github.com/LibrePCB-Libraries) | Components, pin-to-pad maps | ~3k+ | Git | allowed | CC0 / CC BY-SA |
| Horizon EDA pool (github.com/horizon-eda/horizon-pool) | Entities with pin directions; parts with parameters | ~2k+ parts | Git | allowed | CC0 / CC BY-SA |
| ✓ easyeda2kicad.py (github.com/uPesy/easyeda2kicad.py) | Fetches LCSC/EasyEDA symbols, footprints and 3D models per part | LCSC range | Per part | depends on EasyEDA terms | MIT (tool) |
| ✓ SparkFun KiCad and Eagle libraries | Symbols and footprints | ~1k+ | Git | allowed | CC BY-SA 4.0 |
| Adafruit Eagle library (github.com/adafruit/Adafruit-Eagle-Library). The suggested Adafruit KiCad library URL did not resolve | Symbols and footprints | ~1k+ | Git | allowed | CC BY-SA |
| ✓ Digi-Key KiCad library | Symbols and footprints | ~1k+ | Git | allowed | CC BY-SA 4.0 |
| Olimex KiCad library (github.com/OLIMEX/KiCAD) | Symbols and footprints | | Git | allowed | per repository |
| ✓ ai03 Type-C.pretty | USB-C receptacle footprints | ~20 | Git | allowed | MIT |
| SnapMagic, Ultra Librarian, Component Search Engine | Symbols, footprints and 3D models | millions | Per part, login | forbidden for indexing; per-part use only | free for design use |
| EasyEDA / LCSC cloud library | User and LCSC symbols | ~1M+ | Web, internal API | restricted | unknown |

## 4. Open hardware designs as prior art and usage data

Reuse before building: how others wired a part, and known fixes.

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ BoardRepo (boardrepo.com) | Searchable open-hardware board hub; boards readable as `boardrepo.com/{handle}/{slug}.md` | | Web, no account | check terms | per board |
| Kitspace (kitspace.org; did not respond to the check) | Project registry with BOMs and Gerbers | ~1k+ | Web | allowed | per project |
| ✓ OSHWA certification directory (certification.oshwa.org) | Certified projects with licence and repository links | ~2.8k | Web / API | allowed | directory CC BY-SA |
| ✓ CERN Open Hardware Repository (ohwr.org) | Scientific and industrial designs | ~400 | GitLab | allowed | CERN-OHL |
| Hackaday.io | Projects, schematics, build logs | ~40k | Web / API | restricted | per project |
| GitHub / GitLab code search | KiCad and Eagle repositories by file extension | 100k+ repos | API with rate limits | restricted | per repository |
| KiCad "made with KiCad" | Curated product showcase | ~200 | Web | allowed | per project |
| Hugging Face datasets (e.g. microsoft/SchGen_dataset) | KiCad schematics for ML | ~15k schematics | Download | allowed | per dataset |
| Olimex, SparkFun, Adafruit, LibreSolar, BeagleBoard, Arduino | Full sources of shipped boards | thousands of repos | Git / download | allowed | CERN-OHL / CC BY-SA |
| OSHPark shared projects | Shared board files | ~50k | Web | restricted | per project |
| Open Compute Project | Server and power hardware specifications | ~300 | Web | restricted | OCP licence |

## 5. Salvage, teardown and repair data

Identifying a pulled part, knowing a donor board, and finding cell data.

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| ✓ iFixit API (ifixit.com/api/2.0/doc) | Teardowns, chip callouts, part lists, repair steps | ~100k guides | REST API | allowed with attribution | CC BY-NC-SA 3.0 (non-commercial) |
| repair.wiki (bot-protected) | Board-level repair notes, common IC failures | ~2k pages | MediaWiki | allowed | CC BY-SA 4.0 |
| ✓ OpenBoardView (openboardview.org) | Boardview file formats and viewer | | Download | allowed | MIT |
| Badcaps, Elvikom, Vlab.su, Vinafix | Laptop/PSU schematics and boardviews | | Forums, login; Vinafix paid | restricted; Vinafix forbidden | unknown |
| ✓ Console5 tech wiki | Console schematics, capacitor lists, pinouts | ~200 consoles | Web | unknown | unknown |
| ✓ Bitsavers | Vintage databooks, schematics, service manuals | ~100k PDFs | Bulk download | allowed | historical archive |
| Elektrotanya | Consumer electronics service manuals | ~300k | Login | restricted | unknown |
| ✓ Lygte-info (HKJ) | Measured discharge curves and internal resistance of 18650/21700 cells and chargers | ~1k | Web | unknown | proprietary |
| ✓ Second Life Storage | Crowdsourced cell identification (wrapper, brand) | ~1k | Web | unknown | unknown |
| ✓ s-manuals SMD codes; AllTransistors; Hotenda; Turuta | SMD marking code to part number and package | 10k–200k codes | Web; Turuta paid | unknown or restricted | proprietary |
| ✓ pinout.xyz | Raspberry Pi header and HAT pinouts | ~100 | Web / GitHub | allowed | MIT |
| ✓ AllPinouts; pinouts.ru | Connector and cable pinouts | 1k–2k | Web | unknown or restricted | CC BY-SA / proprietary |

## 6. Mechanical and 3D model sources

Mounts, holders, brackets, enclosures and real component STEP files, for fit checks with `integrations/mesh2cad` and the STEP fit check. Record every model's licence; many are non-commercial or no-derivatives.

| Source | Gives | Scale | Access | Automated use | Licence |
|---|---|---|---|---|---|
| Thingiverse (bot-protected) | Printable models: enclosures, mounts | ~2M | Official API with token | allowed through the API | per model (Creative Commons) |
| Printables (bot-protected) | Printable models, some STEP | ~800k | Web, login | restricted | per model |
| MakerWorld | Printable and parametric models | ~500k | Web, login | restricted | per model |
| Thangs (bot-protected) | Geometric search across sites | ~15M indexed | Web, login | restricted | per model |
| Cults3D, MyMiniFactory | Printable models | 200k–1M | Web, login, some paid | restricted | per model |
| GrabCAD library | Engineering CAD, STEP assemblies | ~5.8M | Web, login | restricted | per model |
| Onshape public documents | Parametric CAD, STEP export | ~1M | API with login | restricted | per document |
| ✓ KiCad 3D packages (gitlab.com/kicad/libraries/kicad-packages3D) | STEP/WRL matched to KiCad footprints | ~10k | Git | allowed | CC BY-SA 4.0 |
| TraceParts, 3D ContentCentral, PARTcommunity (CADENAS), Misumi | Supplier component CAD | millions | Web, login | restricted | free for design use |
| McMaster-Carr | Hardware CAD (fasteners, standoffs) | ~500k | Web | forbidden (no automated access) | free for design use |
| Samtec, Molex, TE, Amphenol, Würth | Connector and component STEP models | 50k–500k each | Web | restricted (design use) | proprietary |
| Hammond, Polycase | Enclosure STEP and drawings | 2k–5k | Web | allowed for design use | proprietary |

## Suggested first uses

1. **Logic levels:** IBIS and the MCU pin databases (STM32, Microchip, modm, ESP-IDF) for thresholds, 5 V tolerance and output types.
2. **Ratings:** jlcparts, bulk and open, in place of live LCSC lookups.
3. **Pins:** KiCad and LibrePCB libraries for pin types by part.
4. **Salvage:** SMD marking-code sites and iFixit to identify pulled parts; cell data to read what a closed pack holds (cells are never taken out).
5. **Mechanical:** Thingiverse through its API, and the KiCad 3D packages for component STEP files.

Every datasheet quote that evidence settling verifies should be stored with its source, so HS builds its own checked facts over time.
