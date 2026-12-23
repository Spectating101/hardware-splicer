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

## Test 2: does the glue hold?

Glue a strip of the bracket steel to a spare hard case. After the full cure, hang 0.6 kg on it, 50 mm out from the edge, for a day. **Go on** if it has not moved.

## Test 3: card brackets

Print the templates (below) at 100 % and check the 50 mm line with a ruler. Cut the brackets from stiff card, fold them and tape them on. **Go on** if the hole sits 5 mm from the case's side, every key and socket is free, and the signal is no weaker. Correct the measurements before paying for steel.

## Templates, parts and steps

    PYTHONPATH=src python -m hardware_splicer.fold_deck --spec examples/two_phone_fold/xiaomi_mi_11_lite_5g.unopened.json --out deck

The brackets are 1 mm stainless: send the SVG to a laser or sheet-metal shop. Red lines are cut, blue lines are bent. Other phones need their own measurements in the JSON file.

## In use

- Touch the lower screen. A push of about 0.4 N on the upper one tips the deck over at 140 degrees.
- Do not push the lid past its stop: about 10 N at mid-screen then reaches the glue's limit. A cord between the halves, just shorter than the full opening, prevents it.
- Each phone needs its own charger.
