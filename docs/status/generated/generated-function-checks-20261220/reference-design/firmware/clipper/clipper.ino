// Heat clipper jaw: hold 124 C, never pass 140 C. Reference design written by HS to prove the generated checks.
const int HEATER = 3, CUTOFF = 4, ALARM = 5, PROBE = A0;
const float SETPOINT = 124.0, TRIP = 131.0;
const unsigned long WINDOW_MS = 2000;
bool locked = false;
unsigned long windowStart = 0, badSince = 0;
bool bad = false;
unsigned long hotSince = 0; bool hot = false;
float lastC = -1000; unsigned long lastAt = 0;      // for the probe-fell-off check
float fullSinceC = 0; unsigned long fullSince = 0; bool full = false;

float readC() {                       // 0.5 V at 0 C, 4.5 V at 200 C
  float v = analogRead(PROBE) * 5.0 / 1023.0;
  return (v - 0.5) * 200.0 / 4.0;
}

void setup() {
  pinMode(HEATER, OUTPUT); pinMode(CUTOFF, OUTPUT); pinMode(ALARM, OUTPUT);
  digitalWrite(HEATER, LOW); digitalWrite(ALARM, LOW); digitalWrite(CUTOFF, HIGH);
}

void loop() {
  unsigned long now = millis();
  float v = analogRead(PROBE) * 5.0 / 1023.0;
  float c = readC();
  bool probeBad = v < 0.3 || v > 4.7;
  if (probeBad) { if (!bad) { bad = true; badSince = now; } else if (now - badSince >= 300) locked = true; }
  else bad = false;
  if (c >= TRIP && !probeBad) { if (!hot) { hot = true; hotSince = now; } else if (now - hotSince >= 200) locked = true; }
  else hot = false;
  if (lastC < -999) { lastC = c; lastAt = now; }
  if (now - lastAt >= 500) {                       // a jaw cannot cool 15 C in half a second: the probe has come off
    if (lastC - c > 15.0) locked = true;
    lastC = c; lastAt = now;
  }
  if (full && now - fullSince >= 6000 && c - fullSinceC < 2.0) locked = true;   // full heat for 6 s and no rise
  if (locked) {
    digitalWrite(HEATER, LOW); digitalWrite(CUTOFF, LOW); digitalWrite(ALARM, HIGH);
    return;
  }
  if (now - windowStart >= WINDOW_MS) windowStart = now;
  float duty = 0.3 + (SETPOINT - c) * 0.15;        // feed-forward for the holding loss plus proportional
  if (duty > 1) duty = 1; if (duty < 0) duty = 0;
  if (duty >= 0.99) { if (!full) { full = true; fullSince = now; fullSinceC = c; } } else full = false;
  digitalWrite(HEATER, (now - windowStart) < duty * WINDOW_MS ? HIGH : LOW);
  delay(20);
}
