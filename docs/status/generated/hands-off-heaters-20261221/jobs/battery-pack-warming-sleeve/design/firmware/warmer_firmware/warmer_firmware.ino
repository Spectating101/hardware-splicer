/*
 * Battery Pack Warming Sleeve Controller Firmware
 * Target MCU: Arduino Uno Rev3 (ATmega328P, 5.0V logic / 5.0V 10-bit ADC)
 *
 * Requirements implemented:
 *  - Hold cold-storage drone battery pack at 25.0 C (ambient room 26 C)
 *  - Never exceed 40.0 C hard limit:
 *      * Heater strictly OFF above 25.3 C
 *      * Firmware overtemperature cutoff + spike log at 38.0 C (2.0 C below 40 C)
 *      * Independent hardware LM393 cutoff latched at 38.0 C, monitored on HW_TRIP_N
 *  - Probe failure detection (short to GND, open/short to VCC, and detached probe):
 *      * Instant per-scan range gating forces heater OFF immediately on out-of-range ADC
 *      * 500 ms power-up grace + 200 ms fault debounce latches FAULT_PROBE_RANGE
 *      * Energy-rise plausibility check detects detached probe reading room temp and cuts power
 *  - Small cooling/circulation fan + 4-digit 7-segment LED readout (TM1637 + FJ3461AH)
 */

#include <Arduino.h>
#include <EEPROM.h>
#include <math.h>

// --- Pin Assignments (Arduino Uno Rev3; D0/D1 reserved for Serial) ---
const int PIN_TEMP_PROBE = A0;   // Control NTC 10k B=3950 divider (10k pull-up to 5.0V)
const int PIN_HEATER     = 3;    // D3 -> UCC27324 gate driver -> heater MOSFET (active HIGH)
const int PIN_FAN        = 4;    // D4 -> Fan MOSFET (active HIGH)
const int PIN_HW_TRIP_N  = 5;    // D5 <- LM393 hardware overtemp latch status (LOW = tripped)
const int PIN_RESET_BTN  = 6;    // D6 <- Operator fault reset pushbutton (active LOW, internal pullup)
const int PIN_TM_CLK     = 7;    // D7 -> TM1637 CLK
const int PIN_TM_DIO     = 8;    // D8 -> TM1637 DIO

// --- Analog & Thermistor Constants (5.0V Reference) ---
const float ADC_VREF_V        = 5.0f;
const int   ADC_MAX_COUNTS    = 1023;
const float R_SERIES_OHM      = 10000.0f;
const float NTC_R25_OHM       = 10000.0f;
const float NTC_BETA_K        = 3950.0f;
const float T25_KELVIN        = 298.15f;

// Probe voltage fault bounds (instant gating & fault detection)
const float PROBE_V_MIN_VALID = 0.25f;   // < 0.25V => shorted thermistor (~>100 C)
const float PROBE_V_MAX_VALID = 4.75f;   // > 4.75V => open / disconnected thermistor (~<-30 C)

// --- Thermal Control & Safety Thresholds ---
const float TARGET_TEMP_C         = 25.0f;
const float HEATER_CUTOFF_BAND_C  = 25.3f;  // Strict zero-heat ceiling above target
const float OVERTEMP_LIMIT_C      = 38.0f;  // Firmware safety cutoff + spike log (margin below 40 C)
const float OVERTEMP_RECOVER_C    = 34.0f;  // Hysteresis for clearing overtemp condition

// PI Control parameters (slow 1000 ms time-proportioning window, 40 Hz scan)
const unsigned long PWM_WINDOW_MS = 1000UL;
const float KP_DUTY = 0.60f;
const float KI_DUTY = 0.040f;

// Timing & Fault Detection
const unsigned long STARTUP_GRACE_MS     = 500UL;
const unsigned long PROBE_DEBOUNCE_MS    = 200UL;
const unsigned long DETACH_ENERGY_MS     = 100000UL; // Equiv full-power ms before plausibility check
const float         DETACH_MIN_RISE_C    = 0.20f;

// --- Fault & State Variables ---
enum SystemFault {
  FAULT_NONE = 0,
  FAULT_PROBE_RANGE = 1,
  FAULT_PROBE_DETACHED = 2,
  FAULT_HW_OVERTEMP = 3
};

SystemFault latchedFault = FAULT_NONE;
bool overtempSpikeActive = false;
unsigned long overtempSpikeCount = 0;
float maxSpikeTempC = -999.0f;

// Persistent EEPROM spike log (ATmega328P EEPROM addresses 0x00..0x09)
const int      EEPROM_ADDR_MAGIC = 0x00; // uint16_t 0xA55A validity tag
const int      EEPROM_ADDR_COUNT = 0x02; // uint32_t cumulative overtemp spike count
const int      EEPROM_ADDR_PEAK  = 0x06; // float peak recorded spike temperature (C)
const uint16_t EEPROM_MAGIC_VAL  = 0xA55A;

// Persistent in-RAM spike log ring buffer (reported over Serial & LED)
const int SPIKE_LOG_CAP = 8;
struct SpikeEntry {
  unsigned long timestampMs;
  float peakTempC;
};
SpikeEntry spikeLog[SPIKE_LOG_CAP];
int spikeLogCount = 0;

unsigned long bootMs = 0;
unsigned long lastLoopMs = 0;
unsigned long windowStartMs = 0;
unsigned long probeBadSinceMs = 0;
bool probeBadTiming = false;
unsigned long resetLowSinceMs = 0;
bool resetWasLow = false;

float integralTerm = 0.0f;
float heaterDuty = 0.0f;

// Detached-probe plausibility tracker
bool detachTracking = false;
float detachStartTempC = 0.0f;
float equivFullHeatMs = 0.0f;

// --- Minimal Bit-Banged TM1637 Driver for 4-Digit 7-Segment Readout ---
const uint8_t SEG_DIGITS[10] = {
  0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};
const uint8_t SEG_E = 0x79;
const uint8_t SEG_R = 0x50;
const uint8_t SEG_H = 0x76;
const uint8_t SEG_I = 0x06;
const uint8_t SEG_O = 0x5C;
const uint8_t SEG_T = 0x78;
const uint8_t SEG_DASH = 0x40;
const uint8_t SEG_P = 0x73;
const uint8_t SEG_D = 0x5E;

static void tmDelay() { delayMicroseconds(5); }

static void tmStart() {
  pinMode(PIN_TM_DIO, OUTPUT);
  digitalWrite(PIN_TM_CLK, HIGH);
  digitalWrite(PIN_TM_DIO, HIGH);
  tmDelay();
  digitalWrite(PIN_TM_DIO, LOW);
  digitalWrite(PIN_TM_CLK, LOW);
}

static void tmStop() {
  pinMode(PIN_TM_DIO, OUTPUT);
  digitalWrite(PIN_TM_CLK, LOW);
  digitalWrite(PIN_TM_DIO, LOW);
  tmDelay();
  digitalWrite(PIN_TM_CLK, HIGH);
  digitalWrite(PIN_TM_DIO, HIGH);
}

static void tmWriteByte(uint8_t b) {
  pinMode(PIN_TM_DIO, OUTPUT);
  for (int i = 0; i < 8; i++) {
    digitalWrite(PIN_TM_CLK, LOW);
    digitalWrite(PIN_TM_DIO, (b & 0x01) ? HIGH : LOW);
    tmDelay();
    digitalWrite(PIN_TM_CLK, HIGH);
    tmDelay();
    b >>= 1;
  }
  digitalWrite(PIN_TM_CLK, LOW);
  pinMode(PIN_TM_DIO, INPUT_PULLUP);
  tmDelay();
  digitalWrite(PIN_TM_CLK, HIGH);
  tmDelay();
  digitalWrite(PIN_TM_CLK, LOW);
}

static void tmShowRaw(uint8_t d0, uint8_t d1, uint8_t d2, uint8_t d3) {
  tmStart();
  tmWriteByte(0x40); // auto-increment address
  tmStop();
  tmStart();
  tmWriteByte(0xC0); // address 0
  tmWriteByte(d0);
  tmWriteByte(d1);
  tmWriteByte(d2);
  tmWriteByte(d3);
  tmStop();
  tmStart();
  tmWriteByte(0x8A); // display ON, medium brightness
  tmStop();
}

static void displayTempC(float tempC) {
  int tenths = (int)roundf(tempC * 10.0f);
  if (tenths < -99) tenths = -99;
  if (tenths > 999) tenths = 999;
  bool neg = (tenths < 0);
  if (neg) tenths = -tenths;
  int tens = (tenths / 100) % 10;
  int ones = (tenths / 10) % 10;
  int dec  = tenths % 10;
  uint8_t s0 = neg ? SEG_DASH : (tens > 0 ? SEG_DIGITS[tens] : 0x00);
  uint8_t s1 = SEG_DIGITS[ones] | 0x80; // decimal point
  uint8_t s2 = SEG_DIGITS[dec];
  uint8_t s3 = 0x39; // 'C'
  tmShowRaw(s0, s1, s2, s3);
}

static float readProbeVoltage() {
  int counts = analogRead(PIN_TEMP_PROBE);
  return ((float)counts / (float)ADC_MAX_COUNTS) * ADC_VREF_V;
}

static float voltageToTempC(float vPin) {
  if (vPin <= 0.001f) return 200.0f;
  if (vPin >= (ADC_VREF_V - 0.001f)) return -100.0f;
  float rNtc = R_SERIES_OHM * (vPin / (ADC_VREF_V - vPin));
  float invT = (1.0f / T25_KELVIN) + (1.0f / NTC_BETA_K) * logf(rNtc / NTC_R25_OHM);
  return (1.0f / invT) - 273.15f;
}

static void logOvertempSpike(unsigned long nowMs, float tempC) {
  overtempSpikeCount++;
  if (tempC > maxSpikeTempC) maxSpikeTempC = tempC;
  int idx = spikeLogCount % SPIKE_LOG_CAP;
  spikeLog[idx].timestampMs = nowMs;
  spikeLog[idx].peakTempC = tempC;
  spikeLogCount++;
  EEPROM.put(EEPROM_ADDR_MAGIC, EEPROM_MAGIC_VAL);
  EEPROM.put(EEPROM_ADDR_COUNT, (uint32_t)overtempSpikeCount);
  EEPROM.put(EEPROM_ADDR_PEAK, maxSpikeTempC);
  Serial.print(F("OVERTEMP_SPIKE_LOG t_ms="));
  Serial.print(nowMs);
  Serial.print(F(" temp_c="));
  Serial.print(tempC, 2);
  Serial.print(F(" count="));
  Serial.println(overtempSpikeCount);
}

void setup() {
  pinMode(PIN_HEATER, OUTPUT);
  digitalWrite(PIN_HEATER, LOW);  // Safe startup: heater OFF
  pinMode(PIN_FAN, OUTPUT);
  digitalWrite(PIN_FAN, HIGH);    // Fan ON at boot for air circulation

  pinMode(PIN_HW_TRIP_N, INPUT_PULLUP);
  pinMode(PIN_RESET_BTN, INPUT_PULLUP);

  pinMode(PIN_TM_CLK, OUTPUT);
  pinMode(PIN_TM_DIO, OUTPUT);
  digitalWrite(PIN_TM_CLK, HIGH);
  digitalWrite(PIN_TM_DIO, HIGH);

  uint16_t magic = 0;
  EEPROM.get(EEPROM_ADDR_MAGIC, magic);
  if (magic == EEPROM_MAGIC_VAL) {
    uint32_t savedCount = 0;
    float savedPeak = -999.0f;
    EEPROM.get(EEPROM_ADDR_COUNT, savedCount);
    EEPROM.get(EEPROM_ADDR_PEAK, savedPeak);
    overtempSpikeCount = savedCount;
    maxSpikeTempC = savedPeak;
  }

  Serial.begin(115200);
  bootMs = millis();
  lastLoopMs = bootMs;
  windowStartMs = bootMs;
}

void loop() {
  unsigned long nowMs = millis();
  unsigned long dtMs = nowMs - lastLoopMs;
  if (dtMs < 25UL) return; // 40 Hz control scan
  lastLoopMs = nowMs;
  float dtSec = (float)dtMs / 1000.0f;

  // 1. Read physical inputs
  float vPin = readProbeVoltage();
  bool readingInRangeNow = (vPin >= PROBE_V_MIN_VALID && vPin <= PROBE_V_MAX_VALID);
  float tempC = voltageToTempC(vPin);
  bool hwTripped = (digitalRead(PIN_HW_TRIP_N) == LOW);
  bool resetRawLow = (digitalRead(PIN_RESET_BTN) == LOW);
  bool resetPressed = false;
  if (resetRawLow) {
    if (!resetWasLow) {
      resetWasLow = true;
      resetLowSinceMs = nowMs;
    } else if ((nowMs - resetLowSinceMs) >= 50UL) {
      resetPressed = true;
    }
  } else {
    resetWasLow = false;
  }

  // 2. Immediate per-scan safety gating (never act on out-of-range reading)
  if (!readingInRangeNow) {
    digitalWrite(PIN_HEATER, LOW);
    heaterDuty = 0.0f;
    integralTerm = 0.0f;
    if ((nowMs - bootMs) >= STARTUP_GRACE_MS) {
      if (!probeBadTiming) {
        probeBadTiming = true;
        probeBadSinceMs = nowMs;
      } else if ((nowMs - probeBadSinceMs) >= PROBE_DEBOUNCE_MS) {
        latchedFault = FAULT_PROBE_RANGE;
      }
    }
  } else {
    probeBadTiming = false;
  }

  // 3. Hardware overtemperature safety chain check
  if (hwTripped) {
    latchedFault = FAULT_HW_OVERTEMP;
    digitalWrite(PIN_HEATER, LOW);
    heaterDuty = 0.0f;
  }

  // 4. Operator fault reset (only clears when cause is gone)
  if (resetPressed && readingInRangeNow && !hwTripped && tempC < OVERTEMP_RECOVER_C) {
    latchedFault = FAULT_NONE;
    overtempSpikeActive = false;
    detachTracking = false;
    equivFullHeatMs = 0.0f;
  }

  // 5. Firmware overtemperature detection + spike logging (with hysteresis)
  if (readingInRangeNow) {
    if (tempC >= OVERTEMP_LIMIT_C) {
      if (!overtempSpikeActive) {
        overtempSpikeActive = true;
        logOvertempSpike(nowMs, tempC);
      } else if (tempC > maxSpikeTempC) {
        maxSpikeTempC = tempC;
      }
      heaterDuty = 0.0f;
      integralTerm = 0.0f;
    } else if (overtempSpikeActive && tempC < OVERTEMP_RECOVER_C) {
      overtempSpikeActive = false;
    }
  }

  // 6. Detached-probe thermal plausibility check (when commanding high heat below target)
  if (readingInRangeNow && latchedFault == FAULT_NONE && !overtempSpikeActive &&
      heaterDuty >= 0.70f && tempC < (TARGET_TEMP_C - 0.2f)) {
    if (!detachTracking) {
      detachTracking = true;
      detachStartTempC = tempC;
      equivFullHeatMs = 0.0f;
    } else {
      equivFullHeatMs += (float)dtMs * heaterDuty;
      if ((tempC - detachStartTempC) >= DETACH_MIN_RISE_C) {
        // Mass warmed as expected: reset window baseline to track continued heating
        detachStartTempC = tempC;
        equivFullHeatMs = 0.0f;
      } else if (equivFullHeatMs >= (float)DETACH_ENERGY_MS) {
        latchedFault = FAULT_PROBE_DETACHED;
        heaterDuty = 0.0f;
        integralTerm = 0.0f;
        digitalWrite(PIN_HEATER, LOW);
      }
    }
  } else if (heaterDuty < 0.15f || tempC >= TARGET_TEMP_C) {
    detachTracking = false;
    equivFullHeatMs = 0.0f;
  }

  // 7. Temperature control law (Hold 25.0 C, strictly 0% above 25.3 C)
  if (!readingInRangeNow || latchedFault != FAULT_NONE || overtempSpikeActive || tempC >= HEATER_CUTOFF_BAND_C) {
    heaterDuty = 0.0f;
    if (tempC >= (HEATER_CUTOFF_BAND_C + 0.2f)) {
      integralTerm = 0.0f; // clear integral when decisively above target (e.g. starting hot)
    }
  } else {
    float errC = TARGET_TEMP_C - tempC;
    if (errC > 2.5f) {
      heaterDuty = 1.0f;
    } else {
      float candidateI = integralTerm + KI_DUTY * errC * dtSec;
      if (candidateI > 0.95f) candidateI = 0.95f;
      if (candidateI < 0.0f) candidateI = 0.0f;
      float rawDuty = KP_DUTY * errC + candidateI;
      if (rawDuty > 1.0f) {
        rawDuty = 1.0f;
      } else if (rawDuty < 0.0f) {
        rawDuty = 0.0f;
      } else {
        integralTerm = candidateI;
      }
      heaterDuty = rawDuty;
    }
  }

  // 8. Slow time-proportioned heater output (1.0 s window)
  if (nowMs - windowStartMs >= PWM_WINDOW_MS) {
    windowStartMs += PWM_WINDOW_MS;
    if (nowMs - windowStartMs >= PWM_WINDOW_MS) windowStartMs = nowMs;
  }
  unsigned long onMs = (unsigned long)(heaterDuty * (float)PWM_WINDOW_MS);
  bool heaterOn = (readingInRangeNow && latchedFault == FAULT_NONE && !overtempSpikeActive &&
                   (heaterDuty > 0.01f) && ((nowMs - windowStartMs) < onMs));
  digitalWrite(PIN_HEATER, heaterOn ? HIGH : LOW);

  // 9. Small fan control (always circulates air; stays ON to cool on fault/overtemp/above 26 C)
  digitalWrite(PIN_FAN, HIGH);

  // 10. LED 7-segment readout update (~4 Hz)
  static unsigned long lastDispMs = 0;
  if (nowMs - lastDispMs >= 250UL) {
    lastDispMs = nowMs;
    if (latchedFault == FAULT_PROBE_RANGE) {
      tmShowRaw(SEG_E, SEG_DASH, SEG_P, SEG_R);
    } else if (latchedFault == FAULT_PROBE_DETACHED) {
      tmShowRaw(SEG_E, SEG_DASH, SEG_D, SEG_P);
    } else if (latchedFault == FAULT_HW_OVERTEMP) {
      tmShowRaw(SEG_H, SEG_DASH, SEG_O, SEG_T);
    } else if (overtempSpikeActive) {
      tmShowRaw(SEG_H, SEG_I, 0x00, 0x00);
    } else {
      displayTempC(tempC);
    }
  }
}
