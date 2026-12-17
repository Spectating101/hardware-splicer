/*
 * DDR4 UDIMM Handling Machine Firmware
 * Target: Arduino Mega 2560 (FQBN: arduino:avr:mega)
 *
 * Matches design/machine.json pinout, axis scaling, and station coordinates.
 */

#include <Arduino.h>

// ---------------------------------------------------------------------------
// Pin Definitions (must match machine.json)
// ---------------------------------------------------------------------------
static const uint8_t X_STEP_PIN    = 2;
static const uint8_t X_DIR_PIN     = 3;
static const uint8_t X_ENDSTOP_PIN = 4;

static const uint8_t Y_STEP_PIN    = 5;
static const uint8_t Y_DIR_PIN     = 6;
static const uint8_t Y_ENDSTOP_PIN = 7;

static const uint8_t Z_STEP_PIN    = 8;
static const uint8_t Z_DIR_PIN     = 9;
static const uint8_t Z_ENDSTOP_PIN = 10;

static const uint8_t ENDSTOP_ACTIVE = LOW; // 0 = active LOW switch to GND

static const uint8_t PIN_GRIPPER      = 22; // HIGH = closed, LOW = open
static const uint8_t PIN_EJECTOR      = 23; // HIGH = latches open, LOW = normal
static const uint8_t PIN_TESTER_START = 24; // Output: HIGH starts test
static const uint8_t PIN_TESTER_DONE  = 25; // Input: HIGH while result valid
static const uint8_t PIN_TESTER_PASS  = 26; // Input: HIGH = pass (valid when DONE HIGH)

// ---------------------------------------------------------------------------
// Axis Scaling & Travel Limits (must match machine.json)
// ---------------------------------------------------------------------------
static const long X_STEPS_PER_MM = 40L;
static const long Y_STEPS_PER_MM = 40L;
static const long Z_STEPS_PER_MM = 100L;

static const long X_MAX_STEPS = 390L * X_STEPS_PER_MM; // 15600 steps
static const long Y_MAX_STEPS = 250L * Y_STEPS_PER_MM; // 10000 steps
static const long Z_MAX_STEPS = 95L  * Z_STEPS_PER_MM; // 9500 steps

// Step delays (us between rising edges; fastest speeds: XY ~134 mm/s, Z ~33 mm/s, insert ~9.8 mm/s)
static const unsigned int XY_STEP_DELAY_US  = 160;
static const unsigned int Z_RAPID_DELAY_US  = 280;
static const unsigned int Z_INSERT_DELAY_US = 1000;
static const unsigned int RAMP_STEPS        = 40;

// ---------------------------------------------------------------------------
// Station Coordinates in mm (must match machine.json layout)
// ---------------------------------------------------------------------------
static const uint8_t NUM_INPUT_SLOTS  = 6;
static const uint8_t NUM_OUTPUT_SLOTS = 6;

static const float INPUT_X[NUM_INPUT_SLOTS] = {100.0f, 100.0f, 100.0f, 100.0f, 100.0f, 100.0f};
static const float INPUT_Y[NUM_INPUT_SLOTS] = { 40.0f,  55.0f,  70.0f,  85.0f, 100.0f, 115.0f};
static const float INPUT_Z[NUM_INPUT_SLOTS] = { 55.0f,  55.0f,  55.0f,  55.0f,  55.0f,  55.0f};

static const float SOCKET_X          = 100.0f;
static const float SOCKET_Y          = 185.0f;
static const float SOCKET_Z          =  62.0f;
static const float SOCKET_APPROACH_Z =  50.0f; // Switch to slow insertion feedrate below this Z

static const float OUTPUT_X[NUM_OUTPUT_SLOTS] = {285.0f, 285.0f, 285.0f, 285.0f, 285.0f, 285.0f};
static const float OUTPUT_Y[NUM_OUTPUT_SLOTS] = { 40.0f,  55.0f,  70.0f,  85.0f, 100.0f, 115.0f};
static const float OUTPUT_Z[NUM_OUTPUT_SLOTS] = { 55.0f,  55.0f,  55.0f,  55.0f,  55.0f,  55.0f};

static const float REJECT_X      = 285.0f;
static const float REJECT_Y      = 195.0f;
static const float REJECT_DROP_Z =  50.0f; // Module bottom at 50 + 31.25 = 81.25 mm <= 90.0 z_floor

// Safe travel Z: lowest station top (55.0) - module height (31.25) - clearance (2.0) = 21.75 mm
static const float Z_TRAVEL_MM   = 15.0f;
static const long  Z_SAFE_STEPS  = (long)(21.75f * (float)Z_STEPS_PER_MM);

// Actuator & Tester timing
static const unsigned int  GRIPPER_SETTLE_MS = 150;
static const unsigned int  EJECTOR_SETTLE_MS = 150;
static const unsigned long TEST_TIMEOUT_MS   = 15000UL;

// ---------------------------------------------------------------------------
// Machine State
// ---------------------------------------------------------------------------
static long curXSteps = 0;
static long curYSteps = 0;
static long curZSteps = 0;
static uint8_t nextOutputSlot = 0;

static char cmdBuf[64];
static uint8_t cmdLen = 0;

// ---------------------------------------------------------------------------
// Low-level Stepper & Motion Helpers
// ---------------------------------------------------------------------------
static inline long mmToSteps(float mm, long stepsPerMm) {
  return (long)(mm * (float)stepsPerMm + 0.5f);
}

static inline void pulseStep(uint8_t stepPin, unsigned int delayUs) {
  digitalWrite(stepPin, HIGH);
  delayMicroseconds(5);
  digitalWrite(stepPin, LOW);
  delayMicroseconds(delayUs);
}

static void homeSingleAxis(uint8_t stepPin, uint8_t dirPin, uint8_t endstopPin,
                           long maxSteps, unsigned int stepDelayUs) {
  // Already at or below 0 if endstop reads active
  if (digitalRead(endstopPin) == ENDSTOP_ACTIVE) {
    return;
  }

  // DIR LOW moves toward 0 (-)
  digitalWrite(dirPin, LOW);
  delayMicroseconds(10);

  long limit = maxSteps + 2000L;
  for (long i = 0; i < limit; i++) {
    if (digitalRead(endstopPin) == ENDSTOP_ACTIVE) {
      break;
    }
    pulseStep(stepPin, stepDelayUs);
  }
}

static void homeAll() {
  // Put actuators in safe state before moving axes
  digitalWrite(PIN_GRIPPER, LOW);
  digitalWrite(PIN_EJECTOR, LOW);
  digitalWrite(PIN_TESTER_START, LOW);

  // Z MUST home to 0 first so the head clears trays/socket before XY moves
  homeSingleAxis(Z_STEP_PIN, Z_DIR_PIN, Z_ENDSTOP_PIN, Z_MAX_STEPS, Z_RAPID_DELAY_US);
  curZSteps = 0;

  homeSingleAxis(X_STEP_PIN, X_DIR_PIN, X_ENDSTOP_PIN, X_MAX_STEPS, XY_STEP_DELAY_US);
  curXSteps = 0;

  homeSingleAxis(Y_STEP_PIN, Y_DIR_PIN, Y_ENDSTOP_PIN, Y_MAX_STEPS, XY_STEP_DELAY_US);
  curYSteps = 0;
}

static void moveAxisSteps(uint8_t stepPin, uint8_t dirPin,
                          long &curSteps, long targetSteps, long maxSteps,
                          unsigned int minDelayUs) {
  if (targetSteps < 0) {
    targetSteps = 0;
  }
  if (targetSteps > maxSteps) {
    targetSteps = maxSteps;
  }

  long delta = targetSteps - curSteps;
  if (delta == 0) {
    return;
  }

  bool movingPos = (delta > 0);
  digitalWrite(dirPin, movingPos ? HIGH : LOW);
  delayMicroseconds(10);

  long total = movingPos ? delta : -delta;
  unsigned int ramp = (total / 2 < (long)RAMP_STEPS) ? (unsigned int)(total / 2) : RAMP_STEPS;

  for (long i = 0; i < total; i++) {
    unsigned int delayUs = minDelayUs;
    if (ramp > 0) {
      if (i < (long)ramp) {
        delayUs = minDelayUs + (unsigned int)(((long)(ramp - i) * (long)minDelayUs) / (long)ramp);
      } else if (i >= total - (long)ramp) {
        long rem = total - 1 - i;
        delayUs = minDelayUs + (unsigned int)(((long)(ramp - rem) * (long)minDelayUs) / (long)ramp);
      }
    }

    pulseStep(stepPin, delayUs);
    curSteps += movingPos ? 1L : -1L;
  }
}

static void moveZToMm(float zMm, unsigned int stepDelayUs) {
  long target = mmToSteps(zMm, Z_STEPS_PER_MM);
  moveAxisSteps(Z_STEP_PIN, Z_DIR_PIN,
                curZSteps, target, Z_MAX_STEPS, stepDelayUs);
}

static void moveXYToMm(float xMm, float yMm) {
  // Enforce safe Z height before any XY travel
  if (curZSteps > Z_SAFE_STEPS) {
    moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);
  }
  long targetX = mmToSteps(xMm, X_STEPS_PER_MM);
  long targetY = mmToSteps(yMm, Y_STEPS_PER_MM);
  moveAxisSteps(X_STEP_PIN, X_DIR_PIN,
                curXSteps, targetX, X_MAX_STEPS, XY_STEP_DELAY_US);
  moveAxisSteps(Y_STEP_PIN, Y_DIR_PIN,
                curYSteps, targetY, Y_MAX_STEPS, XY_STEP_DELAY_US);
}

// ---------------------------------------------------------------------------
// Pick / Test / Place Cycle
// ---------------------------------------------------------------------------
static bool runTesterHandshake() {
  digitalWrite(PIN_TESTER_START, HIGH);

  bool passed = false;
  bool gotDone = false;
  unsigned long startMs = millis();

  while (millis() - startMs < TEST_TIMEOUT_MS) {
    if (digitalRead(PIN_TESTER_DONE) == HIGH) {
      passed = (digitalRead(PIN_TESTER_PASS) == HIGH);
      gotDone = true;
      break;
    }
  }

  digitalWrite(PIN_TESTER_START, LOW);

  if (!gotDone) {
    Serial.println(F("WARN tester timeout"));
    return false;
  }

  // Wait briefly for tester to deassert DONE before next test
  unsigned long dropStartMs = millis();
  while (digitalRead(PIN_TESTER_DONE) == HIGH && (millis() - dropStartMs < 500UL)) {
    delay(1);
  }

  return passed;
}

static void processOneModule(uint8_t inIdx) {
  // 1. Pick module from input slot
  digitalWrite(PIN_GRIPPER, LOW);
  digitalWrite(PIN_EJECTOR, LOW);

  moveXYToMm(INPUT_X[inIdx], INPUT_Y[inIdx]);
  moveZToMm(INPUT_Z[inIdx], Z_RAPID_DELAY_US);
  digitalWrite(PIN_GRIPPER, HIGH);
  delay(GRIPPER_SETTLE_MS);
  moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);

  // 2. Carry to socket, seat module, and release gripper before test
  moveXYToMm(SOCKET_X, SOCKET_Y);
  moveZToMm(SOCKET_APPROACH_Z, Z_RAPID_DELAY_US);
  moveZToMm(SOCKET_Z, Z_INSERT_DELAY_US);
  digitalWrite(PIN_GRIPPER, LOW);
  delay(GRIPPER_SETTLE_MS);
  moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);

  // 3. Test handshake
  bool passed = runTesterHandshake();

  // 4. Open socket latches with ejector before gripper removes module
  digitalWrite(PIN_EJECTOR, HIGH);
  delay(EJECTOR_SETTLE_MS);

  moveZToMm(SOCKET_Z, Z_RAPID_DELAY_US);
  digitalWrite(PIN_GRIPPER, HIGH);
  delay(GRIPPER_SETTLE_MS);
  moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);

  digitalWrite(PIN_EJECTOR, LOW);
  delay(100);

  // 5. Sort to next free output slot (pass) or reject bin (fail)
  if (passed && nextOutputSlot < NUM_OUTPUT_SLOTS) {
    uint8_t outIdx = nextOutputSlot++;
    moveXYToMm(OUTPUT_X[outIdx], OUTPUT_Y[outIdx]);
    moveZToMm(OUTPUT_Z[outIdx], Z_RAPID_DELAY_US);
    digitalWrite(PIN_GRIPPER, LOW);
    delay(GRIPPER_SETTLE_MS);
    moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);

    Serial.print(F("IN "));
    Serial.print(inIdx + 1);
    Serial.print(F(" PASS -> OUT "));
    Serial.println(outIdx + 1);
  } else {
    moveXYToMm(REJECT_X, REJECT_Y);
    moveZToMm(REJECT_DROP_Z, Z_RAPID_DELAY_US);
    digitalWrite(PIN_GRIPPER, LOW);
    delay(GRIPPER_SETTLE_MS);
    moveZToMm(Z_TRAVEL_MM, Z_RAPID_DELAY_US);

    Serial.print(F("IN "));
    Serial.print(inIdx + 1);
    if (passed) {
      Serial.println(F(" PASS_OVERFLOW -> REJECT"));
    } else {
      Serial.println(F(" FAIL -> REJECT"));
    }
  }
}

static void runBatch(int count) {
  if (count < 1 || count > (int)NUM_INPUT_SLOTS) {
    Serial.print(F("ERR count out of range: "));
    Serial.println(count);
    return;
  }

  Serial.print(F("START RUN "));
  Serial.println(count);

  for (int i = 0; i < count; i++) {
    processOneModule((uint8_t)i);
  }

  Serial.println(F("DONE"));
}

// ---------------------------------------------------------------------------
// Serial Command Parser
// ---------------------------------------------------------------------------
static bool startsWithIgnoreCase(const char *str, const char *prefix) {
  while (*prefix != '\0') {
    char a = *str++;
    char b = *prefix++;
    if (a >= 'a' && a <= 'z') a -= ('a' - 'A');
    if (b >= 'a' && b <= 'z') b -= ('a' - 'A');
    if (a != b) return false;
  }
  return true;
}

static void handleCommand(const char *line) {
  while (*line == ' ' || *line == '\t') {
    line++;
  }
  if (*line == '\0') {
    return;
  }

  if (startsWithIgnoreCase(line, "RUN") &&
      (line[3] == ' ' || line[3] == '\t' || (line[3] >= '0' && line[3] <= '9'))) {
    const char *arg = line + 3;
    while (*arg == ' ' || *arg == '\t') {
      arg++;
    }
    int n = atoi(arg);
    runBatch(n);
  } else if (startsWithIgnoreCase(line, "HOME")) {
    homeAll();
    Serial.println(F("READY"));
  } else {
    Serial.print(F("ERR unknown: "));
    Serial.println(line);
  }
}

// ---------------------------------------------------------------------------
// Arduino Entry Points
// ---------------------------------------------------------------------------
void setup() {
  // Start serial first so incoming RUN commands during homing buffer in RX ring
  Serial.begin(115200);

  pinMode(X_STEP_PIN, OUTPUT);
  pinMode(X_DIR_PIN, OUTPUT);
  pinMode(X_ENDSTOP_PIN, INPUT_PULLUP);

  pinMode(Y_STEP_PIN, OUTPUT);
  pinMode(Y_DIR_PIN, OUTPUT);
  pinMode(Y_ENDSTOP_PIN, INPUT_PULLUP);

  pinMode(Z_STEP_PIN, OUTPUT);
  pinMode(Z_DIR_PIN, OUTPUT);
  pinMode(Z_ENDSTOP_PIN, INPUT_PULLUP);

  pinMode(PIN_GRIPPER, OUTPUT);
  pinMode(PIN_EJECTOR, OUTPUT);
  pinMode(PIN_TESTER_START, OUTPUT);
  pinMode(PIN_TESTER_DONE, INPUT);
  pinMode(PIN_TESTER_PASS, INPUT);

  digitalWrite(X_STEP_PIN, LOW);
  digitalWrite(X_DIR_PIN, LOW);
  digitalWrite(Y_STEP_PIN, LOW);
  digitalWrite(Y_DIR_PIN, LOW);
  digitalWrite(Z_STEP_PIN, LOW);
  digitalWrite(Z_DIR_PIN, LOW);

  digitalWrite(PIN_GRIPPER, LOW);
  digitalWrite(PIN_EJECTOR, LOW);
  digitalWrite(PIN_TESTER_START, LOW);

  homeAll();
  Serial.println(F("READY"));
}

void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      cmdBuf[cmdLen] = '\0';
      if (cmdLen > 0) {
        handleCommand(cmdBuf);
      }
      cmdLen = 0;
    } else if (cmdLen < (uint8_t)(sizeof(cmdBuf) - 1)) {
      cmdBuf[cmdLen++] = c;
    }
  }
}
