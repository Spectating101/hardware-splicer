#ifndef HEATER_LOAD_SHARE_TYPES_H
#define HEATER_LOAD_SHARE_TYPES_H

#include <Arduino.h>

static const uint8_t NUM_HEATERS = 6;

struct Config {
  uint16_t magic;
  uint8_t  version;
  uint8_t  maxActive;
  uint16_t resumeTimeoutMs;
  uint16_t probeTimeoutMs;
  uint16_t debounceMs;
  uint16_t minOffMs;
  uint16_t staggerCloseMs;
  uint8_t  crc;
};

enum HeaterState : uint8_t {
  ST_UNPROBED = 0, // Waiting for initial boot probe; output LOW
  ST_PROBING  = 1, // Boot probe active; output HIGH, reserves 1 slot
  ST_IDLE     = 2, // Normal ready state; output HIGH, not drawing current
  ST_HEATING  = 3, // Actively heating (sense HIGH); output HIGH, reserves 1 slot
  ST_PAUSED   = 4, // Shed/queued; output LOW
  ST_RESUMING = 5, // Re-closed from queue; output HIGH, waiting for current, reserves 1 slot
  ST_FAULT    = 6  // Contactor welded: output LOW yet current flows; reserves 1 slot while drawing
};

#endif
