# The two-phone cyberdeck: what to do first

Two used phones on an ordinary hinge. Leave both phones unopened: opening them saves about 4 mm and adds the risk of a damaged battery.
Nothing here has been built, and **the link between the two screens has never been tried**. Without the link this is two phones on a hinge, so the link comes first.

## Test 1: do the two screens work as one? (NT$0, about an hour)

Use any two working shop phones. The **main** phone runs everything; the **second** phone shows a second screen of the main one.

1. Second phone: turn on its Wi-Fi hotspot. Main phone: join that hotspot. (Android offers wireless debugging only on a phone that has joined a Wi-Fi network.)
2. Main phone: Settings, About, tap the build number seven times. In Developer options turn on **Wireless debugging**. On Xiaomi also turn on **USB debugging (Security settings)**, or touch will not work.
3. Second phone: install [ScrcpyForAndroid](https://github.com/Miuzarte/ScrcpyForAndroid/releases) (Android 8 or newer; the `arm64-v8a` file suits most phones). It pairs by QR code or by the code the main phone shows. Set its battery saving to "no restrictions", or it drops the link in the background.
4. First mirror the main phone's screen and try touch. Then start a **new virtual display** in its scrcpy options and open an app on it.
5. Use it for 30 minutes.

- **Go on:** the second screen shows its own app, answers touch, stays connected, and the delay does not bother you.
- **Stop:** it keeps dropping, or the delay is annoying. A better hinge will not help.

Write down: the two models, Android versions, the delay you see (film both screens with a third phone in slow motion), battery used, and how hot they get. The link has to be switched on again after the main phone restarts.

## Test 2: do the glue and the stitches hold?

First bend the spare case's edge at the fold side with a fingernail. **It must be hard.** Many cases sold as hard have a soft TPU edge (Nillkin Frosted Shield **Pro**, Spigen Thin Fit): they will not do.

1. Glue a strip of the bracket steel to the case. After the full cure, hang 0.6 kg on it, 50 mm out from the edge, for a day.
2. Hold a second strip with four stitches of 0.3 mm braided fishing line through 1 mm holes in the case's side wall, no glue. Same weight, same day.

**Go on** if neither has moved and the case has not cracked at a hole.

## Test 3: card brackets

Print the templates (below) at 100 % and check the 50 mm line with a ruler. Cut the brackets from stiff card, fold them and tape them on. **Go on** if the hole sits 5 mm from the case's side, every key and socket is free, and the signal is no weaker. Correct the measurements before paying for steel.

## Templates, parts and steps

    PYTHONPATH=src python -m hardware_splicer.fold_deck --spec examples/two_phone_fold/samsung_galaxy_s22.unopened.json --out deck

The brackets are 1 mm stainless: send the SVG to a laser or sheet-metal shop. Red lines are cut, blue lines are bent. `xiaomi_mi_11_lite_5g.unopened.json` is the same for that phone. Other phones need their own measurements in the JSON file.

## Which way round, and the cable

- **The host phone (the "second" one) goes underneath.** The cable takes its only port and it feeds the other phone, so it has to be charged wirelessly, and a deck simply stands on a pad. On top, the pad would have to hang on the lid.
- **The two ports face opposite ends.** The upper phone is upside down so that both phones' keys face outwards; the other way round its keys would sit against the hinge.
- The cable has a right-angled plug at each end, both pointing to the fold. It crosses in a loop beside the hinge at the lower port's end, then runs along the back of the upper half to the far end. Clip it 10 mm from the fold on both cases.
- For two S22 with a 3 mm cable: **269 mm from port to port, so buy 30 cm.** 59 mm lie free between the two clips. The loop's radius is 8.8 mm shut and gets wider as the lid opens, with 21 mm of slack at 140 degrees. No maker's figure for repeated bending of such a cable was found: open and close it 200 times and see whether the link drops.
- The plugs stand out about 10 mm at each end (assumed).

## Charging

- **One charger, one pad under the lower half.** The steel stays 9 mm outside the S22's charging coil, if the coil is 50 mm wide and in the middle of the back (assumed; find it by sliding the phone on the pad). The pad is 2.2 mm from the phone; Samsung [allows a case up to 5 mm, and no metal in between](https://www.samsung.com/us/support/troubleshoot/TSG10013508/).
- Try it with the brackets only taped on: half an hour, reading the battery temperature. Steel this near may heat up or stop the pad.
- On a pad 100 mm across the deck tips at 1.3 N instead of 2.3 N, because its rear foot hangs over the edge.
- The other way is a hub with charging pass-through in the host's port; then the cable starts at the hub.

## Why it is built like this

**Stop.** The hinge had none: the lid went on to flat, or 189 degrees in the hand. Now the lower brackets carry a second M3 rod with a tube, and the upper brackets come to rest on it at 140 degrees. A 10 N push there puts 48 N on the rod and presses the brackets onto the cases. The glue sees 0.06 MPa in shear; 0.31 is counted on. A cord would have worked too, but it hangs out when the deck is shut.

**Tipping.** The same rod is a foot 16 mm behind the hinge. The push at mid-screen that tips two S22:

| Change | Push | Cost |
|---|---|---|
| nothing, 140 degrees (160 degrees) | 0.40 N (0.11 N) | |
| stop at 120 degrees | 0.81 N | less open |
| a phone 30 g heavier underneath | 0.65 N | unequal phones |
| **foot 16 mm behind the hinge, 140 degrees** | **2.3 N** | 16 mm deeper when shut |

A tap is 0.5 N on average, slides 0.8 to 1.2 N, two-finger stretching 2.1 N ([Asakawa 2017](https://doi.org/10.1016/j.jelekin.2017.02.007)). Near the far edge of the screen it takes 1.2 N.

**Glue.** From 3M's data sheets:

| | Shear on polycarbonate | Shear on stainless | Peel |
|---|---|---|---|
| [DP420 epoxy, June 2024](https://aircraftspruce.ca/catalog/pdf/3M-Scotch-Weld-Epoxy-Adhesive-DP420-Black%20TDS.pdf) | 450 psi (3.1 MPa) | 1,800 psi | 25 lb/in on abraded steel |
| [DP8425NS acrylic, October 2016](https://www.farnell.com/datasheets/2167618.pdf) | 1,200 psi (8.3 MPa), the plastic broke first | 3,400 psi | 50 lb/in on etched aluminium |

Neither gives a peel figure on polycarbonate, so a tenth of the shear figure says nothing about peel. Scaled from steel, DP420 would peel at about 0.9 N for each mm of edge; closing the lid pulls with 0.2 N. That estimate is not enough to trust alone, so each bracket is also stitched through the case's side wall, and the stitches hold without any glue (2.4 N each; the line holds about 39 N at a knot). Countersunk screws do not fit: an M2 head is 1.2 mm high and an M1.6 head 0.96 mm (DIN 965), in a wall of about 1.1 mm.

**Phones.** Figures and sources are in the example files.

| | Size, weight | Camera stands out | For the hinge |
|---|---|---|---|
| **Galaxy S22** | 146 x 70.6 x 7.6 mm, 167 g | 1.4 mm | fits: both keys on one side, nothing on the other. **No all-hard case confirmed yet**; look for one before buying phones |
| Mi 11 Lite 5G | 160.5 x 75.7 x 6.8 mm, 159 g | 1.8 mm | fits; no wireless charging that I know of, so it needs the hub |
| [Xperia 10 V](https://www.notebookcheck.net/Sony-Xperia-10-V-review-A-light-smartphone-with-tremendous-staying-power.753471.0.html) | 155 x 68 x 8.3 mm, 159 g | 0.95 mm | the best shape: flat back, straight sides, plain hard cases sold; not chosen because it cannot be charged wirelessly |

## In use

- Both screens can be touched. Press the far edge of the upper one gently.
- The lid rests on its stop. Do not lean on it: the case's rim is all that holds the upper phone.
- Look at the glue and the stitches every month.
