// Coffee sample-roast cooler, Arduino Uno.
// One press of START = one 600 s cycle: suction fan full on, tray turning, jam handling.

const uint8_t PIN_FAN = 9;    // IRLZ44N gate, high = fan on
const uint8_t PIN_FWD = 7;    // L298N IN1
const uint8_t PIN_REV = 8;    // L298N IN2
const uint8_t PIN_START = 2;  // push button to 5 V, external 10k pull-down
const uint8_t PIN_I = A0;     // 1 ohm sense resistor: 1000 mV per A

const unsigned long CYCLE_MS = 600000UL;
const unsigned long MOTOR_DELAY_MS = 600;  // let the fan spin up before the motor starts
const unsigned long BLANK_MS = 450;         // ignore start / reversal inrush
const unsigned long JAM_MS = 200;           // over-current this long = jam
const unsigned long OK_MS = 300;            // normal current this long = turning again
const unsigned long PAUSE_BEFORE_REVERSE_MS = 1500;
const unsigned long REVERSE_MS = 1000;
const unsigned long PAUSE_AFTER_REVERSE_MS = 1000;
const unsigned long LONG_WAIT_MS = 20000;   // rest between retries on a stuck bean
const int JAM_COUNTS = 102;                 // 0.50 A (running ~0.1 A, stalled ~1 A)

enum State { IDLE, SPINUP, RUN, PAUSE1, REVERSE, PAUSE2, WAIT };
State state = IDLE;

unsigned long cycleStart = 0;
unsigned long stateStart = 0;
unsigned long highSince = 0;
unsigned long lowSince = 0;
bool highActive = false;
bool lowActive = false;
bool forward = true;
uint8_t strikes = 0;

bool buttonStable = false;
bool buttonRaw = false;
unsigned long buttonChanged = 0;

void stirOff() {
  digitalWrite(PIN_FWD, LOW);
  digitalWrite(PIN_REV, LOW);
}

void stirDrive(bool fwd) {
  // release the other side first so both inputs are never high together
  if (fwd) {
    digitalWrite(PIN_REV, LOW);
    digitalWrite(PIN_FWD, HIGH);
  } else {
    digitalWrite(PIN_FWD, LOW);
    digitalWrite(PIN_REV, HIGH);
  }
}

void enter(State next, unsigned long now) {
  state = next;
  stateStart = now;
  highActive = false;
  lowActive = false;
  if (next == RUN) stirDrive(forward);
  else if (next == REVERSE) stirDrive(!forward);
  else stirOff();
}

bool startPressed(unsigned long now) {
  bool raw = digitalRead(PIN_START) == HIGH;
  if (raw != buttonRaw) {
    buttonRaw = raw;
    buttonChanged = now;
  }
  if (now - buttonChanged >= 30 && raw != buttonStable) {
    buttonStable = raw;
    return raw;  // true only on the rising edge
  }
  return false;
}

void setup() {
  digitalWrite(PIN_FAN, LOW);
  digitalWrite(PIN_FWD, LOW);
  digitalWrite(PIN_REV, LOW);
  pinMode(PIN_FAN, OUTPUT);
  pinMode(PIN_FWD, OUTPUT);
  pinMode(PIN_REV, OUTPUT);
  pinMode(PIN_START, INPUT);
}

void watchMotor(unsigned long now) {
  if (now - stateStart < BLANK_MS) return;
  if (analogRead(PIN_I) > JAM_COUNTS) {
    lowActive = false;
    if (!highActive) {
      highActive = true;
      highSince = now;
    } else if (now - highSince >= JAM_MS) {
      if (strikes == 0) {
        strikes = 1;
        enter(PAUSE1, now);  // next: reverse pulse
      } else {
        enter(WAIT, now);    // still stuck after reversing: rest, then retry
      }
    }
  } else {
    highActive = false;
    if (!lowActive) {
      lowActive = true;
      lowSince = now;
    } else if (now - lowSince >= OK_MS) {
      strikes = 0;
    }
  }
}

void loop() {
  unsigned long now = millis();
  bool pressed = startPressed(now);

  if (state == IDLE) {
    if (pressed) {
      cycleStart = now;
      forward = true;
      strikes = 0;
      digitalWrite(PIN_FAN, HIGH);
      enter(SPINUP, now);
    }
    return;
  }

  if (now - cycleStart >= CYCLE_MS) {
    digitalWrite(PIN_FAN, LOW);
    enter(IDLE, now);
    return;
  }

  unsigned long inState = now - stateStart;
  switch (state) {
    case SPINUP:
      if (inState >= MOTOR_DELAY_MS) enter(RUN, now);
      break;
    case RUN:
      watchMotor(now);
      break;
    case PAUSE1:
      if (inState >= PAUSE_BEFORE_REVERSE_MS) enter(REVERSE, now);
      break;
    case REVERSE:
      if (inState >= REVERSE_MS) enter(PAUSE2, now);
      break;
    case PAUSE2:
      if (inState >= PAUSE_AFTER_REVERSE_MS) enter(RUN, now);
      break;
    case WAIT:
      if (inState >= LONG_WAIT_MS) {
        forward = !forward;  // try the other way on each retry
        enter(RUN, now);
      }
      break;
    default:
      break;
  }
}
