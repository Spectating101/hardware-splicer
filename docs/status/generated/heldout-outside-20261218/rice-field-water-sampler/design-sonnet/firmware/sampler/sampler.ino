// Three-bottle ditch sampler, Arduino Uno.
// Press start: bottles 1, 2, 3 fill in turn, each until its level switch reads full.
// Dry ditch: detected from pump current, everything stops; press start to resume.

const uint8_t PIN_PUMP = 9;
const uint8_t PIN_VALVE[3] = {4, 5, 6};
const uint8_t PIN_FULL[3] = {10, 11, 12};
const uint8_t PIN_START = 2;
const uint8_t PIN_PUMP_I = A0;
const uint8_t PIN_LED = 13;

const float MV_PER_A = 1000.0;      // 1 ohm shunt
const float NOMINAL_MA = 650.0;     // wet pump current: set to the value measured in test B5
const float FIRST_DRY_FRAC = 0.50;  // first reading below this share of nominal = dry
const float DRY_FRAC = 0.65;        // later: below this share of this run's wet current = dry
const unsigned long BLANK_MS = 1500;       // pump spin-up
const unsigned long WINDOW_MS = 100;       // current averaging window
const uint8_t DRY_WINDOWS = 5;             // consecutive low windows
const unsigned long DEBOUNCE_MS = 30;
const unsigned long BOTTLE_LIMIT_MS = 45000UL; // pumping time per bottle before a fault

enum State { IDLE, FILLING, DRY, DONE, FAULT };
State state = IDLE;

uint8_t bottle = 0;
unsigned long pumpStart = 0, windowStart = 0, lastTick = 0;
unsigned long filled[3] = {0, 0, 0};
float sumMa = 0, wetRef = 0;
unsigned long samples = 0;
uint8_t lowCount = 0;
unsigned long startSince = 0, fullSince = 0;
bool startLatched = false;

void allOff() {
  digitalWrite(PIN_PUMP, LOW);
  for (uint8_t i = 0; i < 3; i++) digitalWrite(PIN_VALVE[i], LOW);
}

void stopIn(State s) {
  allOff();
  state = s;
}

void resetWindow() {
  sumMa = 0;
  samples = 0;
  windowStart = millis();
}

// Open the current bottle's valve, skipping bottles that already read full.
void selectBottle() {
  while (bottle < 3 && digitalRead(PIN_FULL[bottle]) == HIGH) bottle++;
  for (uint8_t i = 0; i < 3; i++)
    if (i != bottle) digitalWrite(PIN_VALVE[i], LOW);
  fullSince = 0;
  if (bottle >= 3) {
    stopIn(DONE);
    return;
  }
  digitalWrite(PIN_VALVE[bottle], HIGH);
}

void beginPumping() {
  state = FILLING;
  selectBottle();
  if (state != FILLING) return;
  digitalWrite(PIN_PUMP, HIGH);
  pumpStart = millis();
  lastTick = pumpStart;
  wetRef = 0;
  lowCount = 0;
  resetWindow();
}

bool startPressed() {
  if (digitalRead(PIN_START) == LOW) {
    startSince = 0;
    startLatched = false;
    return false;
  }
  if (startSince == 0) startSince = millis() | 1;
  if (!startLatched && millis() - startSince >= DEBOUNCE_MS) {
    startLatched = true;
    return true;
  }
  return false;
}

bool ditchDry() {
  sumMa += analogRead(PIN_PUMP_I) * (5000.0 / 1023.0) * (1000.0 / MV_PER_A);
  samples++;
  if (millis() - windowStart < WINDOW_MS) return false;
  float ma = sumMa / samples;
  resetWindow();
  if (millis() - pumpStart < BLANK_MS) return false;

  bool low;
  if (wetRef == 0) {
    low = ma < FIRST_DRY_FRAC * NOMINAL_MA;
    if (!low) wetRef = ma;
  } else {
    low = ma < DRY_FRAC * wetRef;
  }
  lowCount = low ? lowCount + 1 : 0;
  return lowCount >= DRY_WINDOWS;
}

void setup() {
  pinMode(PIN_PUMP, OUTPUT);
  for (uint8_t i = 0; i < 3; i++) {
    pinMode(PIN_VALVE[i], OUTPUT);
    pinMode(PIN_FULL[i], INPUT);
  }
  pinMode(PIN_START, INPUT);
  pinMode(PIN_LED, OUTPUT);
  allOff();
  Serial.begin(115200);
}

void loop() {
  if (startPressed() && state != FILLING) {
    if (state != DRY) {
      bottle = 0;
      filled[0] = filled[1] = filled[2] = 0;
    }
    beginPumping();
    Serial.println(F("start"));
  }

  if (state == FILLING) {
    unsigned long now = millis();
    filled[bottle] += now - lastTick;
    lastTick = now;

    if (digitalRead(PIN_FULL[bottle]) == HIGH) {
      if (fullSince == 0) fullSince = now | 1;
    } else {
      fullSince = 0;
    }

    if (fullSince != 0 && now - fullSince >= DEBOUNCE_MS) {
      digitalWrite(PIN_VALVE[bottle], LOW);
      bottle++;
      selectBottle();
      Serial.println(F("bottle full"));
    } else if (ditchDry()) {
      stopIn(DRY);
      Serial.println(F("dry: check the pump is under water, then press start"));
    } else if (filled[bottle] > BOTTLE_LIMIT_MS) {
      stopIn(FAULT);
      Serial.println(F("fault: bottle never read full"));
    }
  }

  // LED: solid = done, slow blink = dry, fast blink = fault
  bool led = state == DONE || state == FILLING;
  if (state == DRY) led = (millis() / 500) & 1;
  if (state == FAULT) led = (millis() / 100) & 1;
  digitalWrite(PIN_LED, led);
}
