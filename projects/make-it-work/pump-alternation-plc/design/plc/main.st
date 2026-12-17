(* Three-pump alternating pressure control panel - IEC 61131-3 Structured Text *)
(* Target PLC: Delta AS218RX-A (ISPSoft / matiec compatible)                    *)

PROGRAM main
  VAR
    healthy_1_in AT %IX0.0 : BOOL;
    healthy_2_in AT %IX0.1 : BOOL;
    healthy_3_in AT %IX0.2 : BOOL;
    level_in     AT %IX0.3 : BOOL;
    pressure_raw AT %IW0   : INT;

    pump_1_out   AT %QX0.0 : BOOL;
    pump_2_out   AT %QX0.1 : BOOL;
    pump_3_out   AT %QX0.2 : BOOL;
    alarm_out    AT %QX0.3 : BOOL;

    hmi_set_p    AT %MW20000 : INT;
    hmi_use_p    AT %MW20001 : INT;
  END_VAR

  VAR
    init_done    : BOOL;

    (* Fault states and debounce timers *)
    tripped_1    : BOOL;
    tripped_2    : BOOL;
    tripped_3    : BOOL;
    low_water    : BOOL;
    sensor_fault : BOOL;

    t_trip_1     : TON;
    t_rst_1      : TON;
    t_trip_2     : TON;
    t_rst_2      : TON;
    t_trip_3     : TON;
    t_rst_3      : TON;

    t_lvl_low    : TON;
    t_lvl_ok     : TON;

    t_sens_bad   : TON;
    t_sens_ok    : TON;
    t_boot_grace : TON;

    (* Pump command, run-age for FIFO stop, and protection timers *)
    cmd_1        : BOOL;
    cmd_2        : BOOL;
    cmd_3        : BOOL;

    age_1        : REAL;
    age_2        : REAL;
    age_3        : REAL;

    lead_idx     : INT;

    stagger_busy : BOOL;
    t_stagger    : TON;

    stop_busy    : BOOL;
    t_stop_gap   : TON;

    lock_1       : BOOL;
    lock_2       : BOOL;
    lock_3       : BOOL;
    since_start_1 : REAL;
    since_start_2 : REAL;
    since_start_3 : REAL;
    t_lock_1     : TON;
    t_lock_2     : TON;
    t_lock_3     : TON;

    (* Pressure & rate-of-change tracking (200 ms rolling shift register, 2.0 s window) *)
    set_cbar     : INT;
    p_set        : REAL;
    p_bar        : REAL;
    p_prev       : REAL;

    p_h0         : REAL;
    p_h1         : REAL;
    p_h2         : REAL;
    p_h3         : REAL;
    p_h4         : REAL;
    p_h5         : REAL;
    p_h6         : REAL;
    p_h7         : REAL;
    p_h8         : REAL;
    p_h9         : REAL;
    dp_2s        : REAL;
    dp_1s        : REAL;
    t_sample     : TON;
    t_start_ok   : TON;

    (* Staging thresholds *)
    p_on_1       : REAL;
    p_on_2       : REAL;
    p_on_3       : REAL;
    p_off_3      : REAL;
    p_off_2      : REAL;
    p_off_1      : REAL;
    p_emerg_hi   : REAL;

    (* Scratch variables *)
    run_cnt      : INT;
    cand         : INT;
    pick         : INT;
    i            : INT;
    ok_to_add    : BOOL;
    rising_ok    : BOOL;
    rising_fast  : BOOL;
    max_age      : REAL;
    stop_pick    : INT;
    sens_bad_now : BOOL;
    p_jump_bad   : BOOL;
  END_VAR

  (* 1. Convert pressure analog input: 4-20 mA on 250 ohm -> 1-5 V -> 200-1000 counts for 0-10 bar *)
  p_bar := (INT_TO_REAL(pressure_raw) - 200.0) / 80.0;

  (* 2. Cold-start initialization *)
  IF NOT init_done THEN
    init_done := TRUE;
    lead_idx := 0;
    p_prev := p_bar;
    p_h0 := p_bar;
    p_h1 := p_bar;
    p_h2 := p_bar;
    p_h3 := p_bar;
    p_h4 := p_bar;
    p_h5 := p_bar;
    p_h6 := p_bar;
    p_h7 := p_bar;
    p_h8 := p_bar;
    p_h9 := p_bar;
    cmd_1 := FALSE;
    cmd_2 := FALSE;
    cmd_3 := FALSE;
    age_1 := 0.0;
    age_2 := 0.0;
    age_3 := 0.0;
    stagger_busy := FALSE;
    stop_busy := FALSE;
    lock_1 := FALSE;
    lock_2 := FALSE;
    lock_3 := FALSE;
    since_start_1 := 100.0;
    since_start_2 := 100.0;
    since_start_3 := 100.0;
    tripped_1 := FALSE;
    tripped_2 := FALSE;
    tripped_3 := FALSE;
    low_water := FALSE;
    sensor_fault := FALSE;
  END_IF;

  (* 3. HMI setpoint in centibar (200..450; 0 = not set -> default 400 = 4.0 bar) *)
  IF hmi_set_p = 0 THEN
    set_cbar := 400;
  ELSIF hmi_set_p < 200 THEN
    set_cbar := 200;
  ELSIF hmi_set_p > 450 THEN
    set_cbar := 450;
  ELSE
    set_cbar := hmi_set_p;
  END_IF;
  hmi_use_p := set_cbar;
  p_set := INT_TO_REAL(set_cbar) / 100.0;

  (* 4. Staging thresholds relative to p_set, hard-capped below 5.0 bar *)
  p_off_3 := p_set + 0.30;
  IF p_off_3 > 4.70 THEN
    p_off_3 := 4.70;
  END_IF;

  p_off_2 := p_set + 0.48;
  IF p_off_2 > 4.80 THEN
    p_off_2 := 4.80;
  END_IF;

  p_off_1 := p_set + 0.64;
  IF p_off_1 > 4.85 THEN
    p_off_1 := 4.85;
  END_IF;

  p_emerg_hi := p_set + 0.68;
  IF p_emerg_hi > 4.88 THEN
    p_emerg_hi := 4.88;
  END_IF;

  p_on_1 := p_set - 0.43;
  IF p_on_1 > (p_off_1 - 1.04) THEN
    p_on_1 := p_off_1 - 1.04;
  END_IF;

  p_on_2 := p_on_1 - 0.14;
  IF p_on_2 < (p_set - 0.72) THEN
    p_on_2 := p_set - 0.72;
  END_IF;

  p_on_3 := p_on_1 - 0.24;
  IF p_on_3 < (p_set - 0.75) THEN
    p_on_3 := p_set - 0.75;
  END_IF;

  (* 5. Fault monitoring & debouncing *)
  (* 5a. Motor breaker auxiliary contacts (ON = healthy, OFF = tripped) *)
  t_trip_1(IN := NOT healthy_1_in, PT := T#100ms);
  t_rst_1(IN := healthy_1_in, PT := T#500ms);
  IF t_trip_1.Q THEN
    tripped_1 := TRUE;
  ELSIF t_rst_1.Q THEN
    tripped_1 := FALSE;
  END_IF;

  t_trip_2(IN := NOT healthy_2_in, PT := T#100ms);
  t_rst_2(IN := healthy_2_in, PT := T#500ms);
  IF t_trip_2.Q THEN
    tripped_2 := TRUE;
  ELSIF t_rst_2.Q THEN
    tripped_2 := FALSE;
  END_IF;

  t_trip_3(IN := NOT healthy_3_in, PT := T#100ms);
  t_rst_3(IN := healthy_3_in, PT := T#500ms);
  IF t_trip_3.Q THEN
    tripped_3 := TRUE;
  ELSIF t_rst_3.Q THEN
    tripped_3 := FALSE;
  END_IF;

  (* Immediately drop command for any tripped pump *)
  IF tripped_1 THEN
    cmd_1 := FALSE;
  END_IF;
  IF tripped_2 THEN
    cmd_2 := FALSE;
  END_IF;
  IF tripped_3 THEN
    cmd_3 := FALSE;
  END_IF;

  (* 5b. Supply tank float switch: fast trip on low (<0.3s bounce), 1.2s recovery (>0.3s bounce, <5s alarm clear) *)
  t_lvl_low(IN := NOT level_in, PT := T#100ms);
  t_lvl_ok(IN := level_in, PT := T#1200ms);
  IF t_lvl_low.Q THEN
    low_water := TRUE;
  ELSIF t_lvl_ok.Q THEN
    low_water := FALSE;
  END_IF;

  (* 5c. Pressure sensor fault: < 3.6 mA (180 counts) or > 20.8 mA (1040 counts), with 500 ms power-up grace *)
  t_boot_grace(IN := TRUE, PT := T#500ms);
  sens_bad_now := (pressure_raw < 180) OR (pressure_raw > 1040);
  p_jump_bad := ((p_bar - p_prev) > 0.25) OR ((p_prev - p_bar) > 0.25);
  IF NOT sens_bad_now THEN
    p_prev := p_bar;
  END_IF;

  t_sens_bad(IN := sens_bad_now AND t_boot_grace.Q, PT := T#200ms);
  t_sens_ok(IN := NOT sens_bad_now, PT := T#1000ms);
  IF t_sens_bad.Q THEN
    sensor_fault := TRUE;
  ELSIF t_sens_ok.Q THEN
    IF sensor_fault THEN
      p_h0 := p_bar;
      p_h1 := p_bar;
      p_h2 := p_bar;
      p_h3 := p_bar;
      p_h4 := p_bar;
      p_h5 := p_bar;
      p_h6 := p_bar;
      p_h7 := p_bar;
      p_h8 := p_bar;
      p_h9 := p_bar;
    END_IF;
    sensor_fault := FALSE;
  END_IF;

  (* 6. Pressure trend sampling every 200 ms (freeze during invalid/step-jump readings) *)
  IF (NOT sens_bad_now) AND (NOT p_jump_bad) AND (NOT sensor_fault) THEN
    t_sample(IN := TRUE, PT := T#200ms);
    IF t_sample.Q THEN
      p_h9 := p_h8;
      p_h8 := p_h7;
      p_h7 := p_h6;
      p_h6 := p_h5;
      p_h5 := p_h4;
      p_h4 := p_h3;
      p_h3 := p_h2;
      p_h2 := p_h1;
      p_h1 := p_h0;
      p_h0 := p_bar;
      t_sample(IN := FALSE, PT := T#200ms);
    END_IF;
  END_IF;
  dp_2s := p_bar - p_h9;
  dp_1s := p_bar - p_h4;
  rising_ok := (dp_1s >= 0.015) OR ((dp_2s >= 0.04) AND (dp_1s >= 0.005));
  rising_fast := (dp_1s >= 0.04) OR ((dp_2s >= 0.09) AND (dp_1s >= 0.02));

  (* 7. Update pump protection & gap timers (reset TON immediately when Q fires) *)
  t_stagger(IN := stagger_busy, PT := T#2200ms);
  IF t_stagger.Q THEN
    stagger_busy := FALSE;
    t_stagger(IN := FALSE, PT := T#2200ms);
  END_IF;

  t_stop_gap(IN := stop_busy, PT := T#400ms);
  IF t_stop_gap.Q THEN
    stop_busy := FALSE;
    t_stop_gap(IN := FALSE, PT := T#400ms);
  END_IF;

  t_lock_1(IN := lock_1, PT := T#60200ms);
  IF t_lock_1.Q THEN
    lock_1 := FALSE;
    t_lock_1(IN := FALSE, PT := T#60200ms);
  END_IF;

  t_lock_2(IN := lock_2, PT := T#60200ms);
  IF t_lock_2.Q THEN
    lock_2 := FALSE;
    t_lock_2(IN := FALSE, PT := T#60200ms);
  END_IF;

  t_lock_3(IN := lock_3, PT := T#60200ms);
  IF t_lock_3.Q THEN
    lock_3 := FALSE;
    t_lock_3(IN := FALSE, PT := T#60200ms);
  END_IF;

  (* 8. Main pump staging & alternation logic *)
  ok_to_add := FALSE;
  IF low_water OR sensor_fault THEN
    (* Stop all pumps immediately on dry-run risk or invalid pressure *)
    cmd_1 := FALSE;
    cmd_2 := FALSE;
    cmd_3 := FALSE;
  ELSIF (NOT sens_bad_now) AND (NOT p_jump_bad) THEN
    (* Count running pumps *)
    run_cnt := 0;
    IF cmd_1 THEN
      run_cnt := run_cnt + 1;
    END_IF;
    IF cmd_2 THEN
      run_cnt := run_cnt + 1;
    END_IF;
    IF cmd_3 THEN
      run_cnt := run_cnt + 1;
    END_IF;

    (* Emergency overpressure cut-out *)
    IF p_bar >= p_emerg_hi THEN
      cmd_1 := FALSE;
      cmd_2 := FALSE;
      cmd_3 := FALSE;

    (* Check if a pump should be stopped (FIFO: stop longest-running pump first) *)
    ELSIF (NOT stop_busy) AND (
      ((run_cnt >= 3) AND (p_bar >= p_off_3)) OR
      ((run_cnt = 2) AND (p_bar >= p_off_2)) OR
      ((run_cnt = 1) AND (p_bar >= p_off_1))
    ) THEN
      max_age := -1.0;
      stop_pick := -1;
      IF cmd_1 AND (age_1 > max_age) THEN
        max_age := age_1;
        stop_pick := 0;
      END_IF;
      IF cmd_2 AND (age_2 > max_age) THEN
        max_age := age_2;
        stop_pick := 1;
      END_IF;
      IF cmd_3 AND (age_3 > max_age) THEN
        max_age := age_3;
        stop_pick := 2;
      END_IF;

      IF stop_pick = 0 THEN
        cmd_1 := FALSE;
        stop_busy := TRUE;
      ELSIF stop_pick = 1 THEN
        cmd_2 := FALSE;
        stop_busy := TRUE;
      ELSIF stop_pick = 2 THEN
        cmd_3 := FALSE;
        stop_busy := TRUE;
      END_IF;

    (* Check if another pump should be started (valid pressure, not in stagger) *)
    ELSIF NOT stagger_busy THEN
      IF (run_cnt = 0) AND (p_bar < p_on_1) THEN
        ok_to_add := TRUE;
      ELSIF (run_cnt = 1) AND (p_bar < p_on_2) AND ((NOT rising_ok) OR ((p_bar < (p_set - 0.65)) AND (NOT rising_fast))) THEN
        ok_to_add := TRUE;
      ELSIF (run_cnt = 2) AND (p_bar < p_on_3) AND ((NOT rising_ok) OR ((p_bar < (p_set - 0.65)) AND (NOT rising_fast))) THEN
        ok_to_add := TRUE;
      END_IF;
    END_IF;
  END_IF;

  (* Require 100 ms continuous valid low-pressure confirmation before starting a pump *)
  t_start_ok(IN := ok_to_add, PT := T#100ms);
  IF t_start_ok.Q THEN
    pick := -1;
    (* Strict 60.2 s start cooldown: never restart a pump within 60 s of its last start *)
    FOR i := 0 TO 2 DO
      cand := (lead_idx + i) MOD 3;
      IF cand = 0 THEN
        IF (NOT cmd_1) AND (NOT tripped_1) AND (NOT lock_1) AND (since_start_1 >= 60.15) THEN
          pick := 0;
          EXIT;
        END_IF;
      ELSIF cand = 1 THEN
        IF (NOT cmd_2) AND (NOT tripped_2) AND (NOT lock_2) AND (since_start_2 >= 60.15) THEN
          pick := 1;
          EXIT;
        END_IF;
      ELSE
        IF (NOT cmd_3) AND (NOT tripped_3) AND (NOT lock_3) AND (since_start_3 >= 60.15) THEN
          pick := 2;
          EXIT;
        END_IF;
      END_IF;
    END_FOR;

    IF pick = 0 THEN
      cmd_1 := TRUE;
      t_lock_1(IN := FALSE, PT := T#60200ms);
      lock_1 := TRUE;
      since_start_1 := 0.0;
      stagger_busy := TRUE;
      t_start_ok(IN := FALSE, PT := T#100ms);
      IF run_cnt = 0 THEN
        lead_idx := 1;
      END_IF;
    ELSIF pick = 1 THEN
      cmd_2 := TRUE;
      t_lock_2(IN := FALSE, PT := T#60200ms);
      lock_2 := TRUE;
      since_start_2 := 0.0;
      stagger_busy := TRUE;
      t_start_ok(IN := FALSE, PT := T#100ms);
      IF run_cnt = 0 THEN
        lead_idx := 2;
      END_IF;
    ELSIF pick = 2 THEN
      cmd_3 := TRUE;
      t_lock_3(IN := FALSE, PT := T#60200ms);
      lock_3 := TRUE;
      since_start_3 := 0.0;
      stagger_busy := TRUE;
      t_start_ok(IN := FALSE, PT := T#100ms);
      IF run_cnt = 0 THEN
        lead_idx := 0;
      END_IF;
    END_IF;
  END_IF;

  (* 9. Update run-age and time-since-start counters (0.02 s per 20 ms scan) *)
  IF cmd_1 THEN
    age_1 := age_1 + 0.02;
  ELSE
    age_1 := 0.0;
  END_IF;
  IF cmd_2 THEN
    age_2 := age_2 + 0.02;
  ELSE
    age_2 := 0.0;
  END_IF;
  IF cmd_3 THEN
    age_3 := age_3 + 0.02;
  ELSE
    age_3 := 0.0;
  END_IF;

  IF since_start_1 < 3600.0 THEN
    since_start_1 := since_start_1 + 0.02;
  END_IF;
  IF since_start_2 < 3600.0 THEN
    since_start_2 := since_start_2 + 0.02;
  END_IF;
  IF since_start_3 < 3600.0 THEN
    since_start_3 := since_start_3 + 0.02;
  END_IF;

  (* 10. Drive physical outputs *)
  pump_1_out := cmd_1;
  pump_2_out := cmd_2;
  pump_3_out := cmd_3;
  alarm_out := tripped_1 OR tripped_2 OR tripped_3 OR low_water OR sensor_fault;

END_PROGRAM

CONFIGURATION cfg
  RESOURCE res ON PLC
    TASK main_task(INTERVAL := T#20ms, PRIORITY := 0);
    PROGRAM inst WITH main_task : main;
  END_RESOURCE
END_CONFIGURATION
