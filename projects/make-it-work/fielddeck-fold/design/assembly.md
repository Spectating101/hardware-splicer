# FieldDeck Fold — Assembly, Wiring & First Power-Up

## 1. Mechanical Preparation
1. Print `mechanical/lower_base.stl`, `mechanical/upper_lid.stl`, and `mechanical/hinge_carrier.stl` in PETG or PA12 (`0.20 mm` layer height, `3` perimeters = `1.8 mm` solid walls, no supports inside the FPC loop slot).
2. Press-fit the two salvaged New 3DS XL friction/detent hinge barrels into the left and right hinge pockets (`Y = 18..32 mm` and `Y = 132..146 mm`) and secure with `hinge_carrier.stl`.

## 2. Upper Lid Assembly
1. Seat the upper `Waveshare 5-DSI-TOUCH-A` module (`129.0 x 72.8 x 5.26 mm`) into the upper lid bezel recess and secure with four M2.5x4 screws.
2. Mount the two `1510` 8-ohm 1W cavity speakers into the left and right lid chambers (`Y = 4..14 mm` and `Y = 150..160 mm`).
3. Route the `64 mm` 22-pin `0.5 mm` FFC/FPC display+I2C cable around the `R = 3.5 mm` hinge barrel into the `22.0 mm` rolling loop slot (`6.4 mm` gap) in the lower base before closing the hinge cap.

## 3. Lower Base & Electronics Assembly
1. Mount the lower `Waveshare 5-DSI-TOUCH-A` touch screen into the lower top deck (`Z = 8.9..14.16 mm`) and install the left and right `control_deck` PCBs with the two 3DS analog slide pads, conductive silicone membranes, and `6x6x3.1 mm` tactile switches.
2. Seat the Raspberry Pi CM5 onto the `main_carrier` PCB 100-pin 0.4 mm receptacles, apply thermal pad + `0.8 mm` 6061-T6 aluminum spreader, and attach the `25x25x3.0 mm` 5V PWM blower aligned with the rear louver.
3. Place the `5000 mAh` 1S LiPo pouch cell in the left underside bay (`Y = 20..80 mm`) and connect its JST-PH 2-pin lead to `J5` (`VBAT_1S`) **last**.

## 4. First Power-Up Sequence
1. Flash `firmware/gp2040_board_config.h` build onto the RP2040 (`BOOTSEL` over USB) and copy `firmware/cm5_config.txt` to `/boot/firmware/config.txt` on the CM5 eMMC.
2. Connect a 5V/3A USB-C PD supply to `J1`: verify `V5_SYS = 5.00 V +/- 0.15 V` on `C2` before pressing the power button (`SW5`).
