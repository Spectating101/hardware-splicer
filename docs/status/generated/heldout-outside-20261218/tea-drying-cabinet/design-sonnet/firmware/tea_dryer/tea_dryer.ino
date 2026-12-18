// Tea tray drying cabinet - Arduino Uno Rev3 (ATmega328P, 5 V, 16 MHz).
// D6 heater MOSFET gate (PWM), D9 fan PWM (25 kHz, Timer1), D2 fan tach, A0 TMP36.

const uint8_t PIN_HEATER = 6;
const uint8_t PIN_FAN = 9;      // OC1A
const uint8_t PIN_TACH = 2;     // INT0
const uint8_t PIN_TEMP = A0;

const float SETPOINT_C = 40.0;
const float FAN_DUTY = 0.55;
const float KP = 0.30;          // heater duty per K
const float KI = 0.008;         // heater duty per K per second
const float CUTOUT_C = 47.0;    // software over-temperature
const float RESUME_C = 44.0;

const unsigned long CONTROL_MS = 100;
const unsigned long TACH_TIMEOUT_MS = 600;
const unsigned long SPINUP_MS = 2500;

volatile unsigned long tachEdges = 0;
volatile unsigned long lastEdgeMs = 0;

bool fanRunning = false;
bool faultLatched = false;      // cleared only by power cycle / reset
bool overTemp = false;
bool integralSet = false;
uint8_t badReads = 0;
float integral = 0.0;
unsigned long lastControlMs = 0;
unsigned long lastReportMs = 0;

void onTach() {
  tachEdges++;
  lastEdgeMs = millis();
}

void setFan(float duty) {
  OCR1A = (uint16_t)(duty * ICR1 + 0.5);
}

void setHeater(float duty) {
  analogWrite(PIN_HEATER, (int)(duty * 255.0 + 0.5));
}

float readTempC(bool &ok) {
  unsigned long sum = 0;
  for (uint8_t i = 0; i < 16; i++) sum += analogRead(PIN_TEMP);
  float volts = (sum / 16.0 + 0.5) * 5.0 / 1024.0;
  ok = volts > 0.3 && volts < 1.7;      // -20 C .. 120 C; outside = broken sensor
  return (volts - 0.5) / 0.01;
}

void setup() {
  digitalWrite(PIN_HEATER, LOW);
  pinMode(PIN_HEATER, OUTPUT);
  pinMode(PIN_TACH, INPUT_PULLUP);
  pinMode(PIN_FAN, OUTPUT);

  // Timer1 fast PWM, TOP = ICR1, no prescaler: 16 MHz / 640 = 25 kHz
  TCCR1A = _BV(COM1A1) | _BV(WGM11);
  TCCR1B = _BV(WGM13) | _BV(WGM12) | _BV(CS10);
  ICR1 = 639;
  setFan(FAN_DUTY);

  attachInterrupt(digitalPinToInterrupt(PIN_TACH), onTach, CHANGE);
  Serial.begin(115200);
}

void loop() {
  unsigned long now = millis();
  if (now - lastControlMs < CONTROL_MS) return;
  float dt = (now - lastControlMs) / 1000.0;
  lastControlMs = now;

  noInterrupts();
  unsigned long edges = tachEdges;
  unsigned long edgeAt = lastEdgeMs;
  interrupts();
  now = millis();

  if (!fanRunning) {
    if (edges >= 4) fanRunning = true;
    else if (now > SPINUP_MS) faultLatched = true;
  } else if (now - edgeAt > TACH_TIMEOUT_MS) {
    faultLatched = true;
  }

  bool sensorOk;
  float t = readTempC(sensorOk);
  // one bad read turns the heater off; a second of them latches the fault
  if (sensorOk) badReads = 0;
  else if (++badReads >= 10) faultLatched = true;
  if (t >= CUTOUT_C) overTemp = true;
  else if (t <= RESUME_C) overTemp = false;

  float duty = 0.0;
  if (fanRunning && sensorOk && !faultLatched && !overTemp) {
    float error = SETPOINT_C - t;
    if (!integralSet) {
      integral = (t > SETPOINT_C) ? 0.3 : 0.65;
      integralSet = true;
    }
    float u = KP * error + integral;
    // integrate only when not driving further into saturation
    if (fabs(error) < 4.0 && !(u >= 1.0 && error > 0) && !(u <= 0.0 && error < 0)) {
      integral = constrain(integral + KI * error * dt, 0.0, 1.0);
    }
    duty = constrain(KP * error + integral, 0.0, 1.0);
  }
  setHeater(duty);

  if (now - lastReportMs >= 1000) {
    lastReportMs = now;
    Serial.print(F("T=")); Serial.print(t, 1);
    Serial.print(F(" heater=")); Serial.print(duty, 2);
    Serial.print(F(" fan=")); Serial.print(fanRunning && !faultLatched ? F("ok") : F("--"));
    Serial.println(faultLatched ? F(" FAULT") : F(""));
  }
}
