// Orchid bench mister: sensor-feedback misting + continuous airflow (Arduino Uno).
const uint8_t PIN_PUMP = 4;       // MOSFET module, HIGH = pump on
const uint8_t PIN_FAN1 = 9;       // fan 1 PWM control wire
const uint8_t PIN_FAN2 = 10;      // fan 2 PWM control wire
const uint8_t PIN_WET = A0;       // leaf wetness, 0 V = dry, 3.5 V = soaked (calibrate)
const uint8_t PIN_DRY = 2;        // reservoir sensor: HIGH = dry or wire broken

const float V_AT_0 = 0.0;
const float V_AT_100 = 3.5;

const float MIST_BELOW = 66.0;    // start a pulse below this wetness
const float SOAK_BELOW = 72.0;    // during the hourly soak window
const float STOP_AT = 74.0;       // never pump at or above this
const unsigned long PULSE_MS = 500;   // short, so one pulse cannot flood the bench
const unsigned long REST_MS = 2000;  // lets the water land and the sensor catch up
const unsigned long HOUR_MS = 3600000UL;
const unsigned long SOAK_MS = 180000UL;           // 3 minutes at the top of each hour
const unsigned long MAX_PUMP_MS_PER_HOUR = 600000UL;  // failed-sensor protection

// 145/255 = 57% duty: fans about 4.5 W each, so pump + fans + controller stay under 30 W.
const uint8_t FAN_DUTY = 145;

bool pumping = false;
unsigned long pulseStart = 0, restStart = 0, lastLoop = 0;
unsigned long hourStart = 0, pumpMsThisHour = 0;
bool everPumped = false;

float wetness() {
  float v = analogRead(PIN_WET) * 5.0 / 1023.0;
  float pct = (v - V_AT_0) * 100.0 / (V_AT_100 - V_AT_0);
  return constrain(pct, 0.0, 100.0);
}

void setPump(bool on) {
  pumping = on;
  digitalWrite(PIN_PUMP, on ? HIGH : LOW);
}

void setup() {
  pinMode(PIN_PUMP, OUTPUT);
  setPump(false);
  pinMode(PIN_DRY, INPUT_PULLUP);
  pinMode(PIN_FAN1, OUTPUT);
  pinMode(PIN_FAN2, OUTPUT);
  analogWrite(PIN_FAN1, FAN_DUTY);
  analogWrite(PIN_FAN2, FAN_DUTY);
  Serial.begin(9600);
}

void loop() {
  unsigned long now = millis();
  if (now - hourStart >= HOUR_MS) { hourStart += HOUR_MS; pumpMsThisHour = 0; }
  if (pumping) pumpMsThisHour += now - lastLoop;
  lastLoop = now;

  float wet = wetness();
  bool dry = digitalRead(PIN_DRY) == HIGH;
  bool soak = now >= HOUR_MS && (now % HOUR_MS) < SOAK_MS;
  float startBelow = soak ? SOAK_BELOW : MIST_BELOW;

  if (pumping) {
    if (dry || wet >= STOP_AT || now - pulseStart >= PULSE_MS) {
      setPump(false);
      restStart = now;
    }
  } else if (!dry && wet < startBelow && pumpMsThisHour < MAX_PUMP_MS_PER_HOUR &&
             (!everPumped || now - restStart >= REST_MS)) {
    everPumped = true;
    pulseStart = now;
    setPump(true);
  }
  delay(20);
}
