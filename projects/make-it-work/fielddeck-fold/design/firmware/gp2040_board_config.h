/* FieldDeck Fold RP2040 GP2040-CE Board Pinout Configuration */
#pragma once

#define BOARD_CONFIG_LABEL "FieldDeck Fold Control Deck"

// Digital Gamepad Buttons (active low with internal pull-ups)
#define GPIO_PIN_00 GpioAction::BUTTON_PRESS_B1      // A
#define GPIO_PIN_01 GpioAction::BUTTON_PRESS_B2      // B
#define GPIO_PIN_02 GpioAction::BUTTON_PRESS_L1      // L
#define GPIO_PIN_03 GpioAction::BUTTON_PRESS_R1      // R
#define GPIO_PIN_04 GpioAction::BUTTON_PRESS_A1      // Home
#define GPIO_PIN_05 GpioAction::BUTTON_PRESS_B3      // X
#define GPIO_PIN_06 GpioAction::BUTTON_PRESS_B4      // Y
#define GPIO_PIN_07 GpioAction::BUTTON_PRESS_S1      // Select
#define GPIO_PIN_08 GpioAction::BUTTON_PRESS_S2      // Start
#define GPIO_PIN_09 GpioAction::BUTTON_PRESS_UP      // D-pad Up
#define GPIO_PIN_10 GpioAction::BUTTON_PRESS_DOWN    // D-pad Down
#define GPIO_PIN_11 GpioAction::BUTTON_PRESS_LEFT    // D-pad Left
#define GPIO_PIN_12 GpioAction::BUTTON_PRESS_RIGHT   // D-pad Right

// Dual 3DS Analog Circle Pads (10k potentiometers on ADC0..ADC3)
#define ANALOG_ADC_1_VRX 26
#define ANALOG_ADC_1_VRY 27
#define ANALOG_ADC_2_VRX 28
#define ANALOG_ADC_2_VRY 29
#define ANALOG_SMOOTHING_ENABLED 1
