# Design & Salvage Decisions

Note: `inventory.json` is not present in this job (no client-owned spare parts inventory supplied). Below are the salvage-vs-buy engineering and economic decisions against the HS donor catalogue (labour valued at NT$600/hr, 2.0 h per donor stripped + 0.5 h per salvaged line first-tested).

| Component | Decision | Donor / Part | Cost Breakdown | Rationale |
|---|---|---|---|---|
| Drying chamber structural frame | **Salvage** | `printer-3d-broken` (`ENDER3-FRAME-2020`) | NT$1,500 donor + 2.5 h labour | Straight 2020/2040 aluminum extrusions and corner brackets form a rigid 500x500x600 mm drying rack cheaper than buying new extrusion stock. |
| 24 V DC bus supply | **Salvage** | `printer-3d-broken` (`LRS-350-24-SALVAGED`) | NT$0 extra (same donor) + 0.5 h test | Already included in the `printer-3d-broken` donor; 24 V / 10-14.6 A easily feeds both the 12 V fan buck and 5 V logic buck once AC selector is verified at 230 V. |
| Circulation blower | **Salvage** | `server-rack-fans` (`PFC1212DE-SALVAGED`) | NT$180 donor + 2.5 h labour | 12 V 1-4 A 60-252.85 CFM server fan moves high static-pressure air across the finned PTC heater and polycarbonate ducting at fraction of new cost. |
| 230 V heater | **Buy new** | `PTC-230V-300W` | NT$380 | Donor heaters (`toaster-oven-used`, `hair-dryer-used`, `hot-water-dispenser-kettle`, `rice-cooker-used`) run at >200-600 C or bare glowing coils and 800-1800 W, posing overshoot/ignition risks for a 55 C max box; self-limiting 300 W PTC costs less than stripping a donor. |
| Thermal cutoff fuse (72 C) | **Buy new** | `P0-72C-10A` | NT$20 | Donor TCOs from hair dryers/kettles/rice cookers are rated 121-192 C (above 55 C ceiling) and degraded by prior use/removal; new 72 C fuse is NT$20. |
| 24 V -> 12 V fan rail | **Buy new** | `XL4015-12V-BUCK` | NT$85 | A separate `server-psu-12v` brick costs NT$300-650 + 2.5 h labour and adds unnecessary bulk when the salvaged 24 V PSU is already in the machine. |
| Drop-in M5 T-nuts (pack of 20) | **Buy new** | `M5-TNUT-2020` | NT$60 | `printer-3d-broken` provides the main frame and gantry brackets, but lacks enough spare drop-in M5 T-nuts to attach all 4 polycarbonate panels, fan guard, and control box. |
| Control electronics enclosure | **Buy new (3D print)** | `ENCL-PETG-PRINT` | NT$120 | `ups-dead-battery` enclosure exceeds the 500 g electronics enclosure mass cap and lacks 2020 mounting/panel cutouts; 85 g PETG print fits cleanly and stays at 240 g total assembly mass. |
