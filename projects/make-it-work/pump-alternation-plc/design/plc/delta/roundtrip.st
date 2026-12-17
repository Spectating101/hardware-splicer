(* Three-pump alternating pressure control panel - IEC 61131-3 Structured Text *)
(* Target PLC: Delta AS218RX-A (ISPSoft / matiec compatible)                    *)

FUNCTION_BLOCK DFB_TON
  VAR_INPUT IN : BOOL; PT : INT; TMR_IN : INT; END_VAR
  VAR_OUTPUT Q : BOOL; ET : INT; ErrCode : WORD; END_VAR
  VAR tm : TON; END_VAR
  tm(IN := IN, PT := T#1s * (INT_TO_REAL(PT) / 10.0));
  Q := tm.Q; ET := 0; ErrCode := 0;
END_FUNCTION_BLOCK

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

    t_trip_1     : DFB_TON;
    t_rst_1      : DFB_TON;
    t_trip_2     : DFB_TON;
    t_rst_2      : DFB_TON;
    t_trip_3     : DFB_TON;
    t_rst_3      : DFB_TON;

    t_lvl_low    : DFB_TON;
    t_lvl_ok     : DFB_TON;

    t_sens_bad   : DFB_TON;
    t_sens_ok    : DFB_TON;
    t_boot_grace : DFB_TON;

    (* Pump command, run-age for FIFO stop, and protection timers *)
    cmd_1        : BOOL;
    cmd_2        : BOOL;
    cmd_3        : BOOL;

    age_1        : REAL;
    age_2        : REAL;
    age_3        : REAL;

    lead_idx     : INT;

    stagger_busy : BOOL;
    t_stagger    : DFB_TON;

    stop_busy    : BOOL;
    t_stop_gap   : DFB_TON;

    lock_1       : BOOL;
    lock_2       : BOOL;
    lock_3       : BOOL;
    since_start_1 : REAL;
    since_start_2 : REAL;
    since_start_3 : REAL;
    t_lock_1     : DFB_TON;
    t_lock_2     : DFB_TON;
    t_lock_3     : DFB_TON;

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
    t_sample     : DFB_TON;
    t_start_ok   : DFB_TON;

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
  VAR
    dfb_err : WORD;
    t_trip_1_in : BOOL;
    t_trip_1_q : BOOL;
    t_trip_1_et : INT;
    t_rst_1_in : BOOL;
    t_rst_1_q : BOOL;
    t_rst_1_et : INT;
    t_trip_2_in : BOOL;
    t_trip_2_q : BOOL;
    t_trip_2_et : INT;
    t_rst_2_in : BOOL;
    t_rst_2_q : BOOL;
    t_rst_2_et : INT;
    t_trip_3_in : BOOL;
    t_trip_3_q : BOOL;
    t_trip_3_et : INT;
    t_rst_3_in : BOOL;
    t_rst_3_q : BOOL;
    t_rst_3_et : INT;
    t_lvl_low_in : BOOL;
    t_lvl_low_q : BOOL;
    t_lvl_low_et : INT;
    t_lvl_ok_in : BOOL;
    t_lvl_ok_q : BOOL;
    t_lvl_ok_et : INT;
    t_sens_bad_in : BOOL;
    t_sens_bad_q : BOOL;
    t_sens_bad_et : INT;
    t_sens_ok_in : BOOL;
    t_sens_ok_q : BOOL;
    t_sens_ok_et : INT;
    t_boot_grace_in : BOOL;
    t_boot_grace_q : BOOL;
    t_boot_grace_et : INT;
    t_stagger_in : BOOL;
    t_stagger_q : BOOL;
    t_stagger_et : INT;
    t_stop_gap_in : BOOL;
    t_stop_gap_q : BOOL;
    t_stop_gap_et : INT;
    t_lock_1_in : BOOL;
    t_lock_1_q : BOOL;
    t_lock_1_et : INT;
    t_lock_2_in : BOOL;
    t_lock_2_q : BOOL;
    t_lock_2_et : INT;
    t_lock_3_in : BOOL;
    t_lock_3_q : BOOL;
    t_lock_3_et : INT;
    t_sample_in : BOOL;
    t_sample_q : BOOL;
    t_sample_et : INT;
    t_start_ok_in : BOOL;
    t_start_ok_q : BOOL;
    t_start_ok_et : INT;
    hs_t1 : REAL;
    hs_t2 : REAL;
  END_VAR
  (* 1. Convert pressure analog input: 4-20 mA on 250 ohm -> 1-5 V -> 200-1000 counts for 0-10 bar *)
  hs_t1 := INT_TO_REAL(pressure_raw);
  p_bar := (hs_t1 - 200.0) / 80.0;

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
  hs_t2 := INT_TO_REAL(set_cbar);
  p_set := hs_t2 / 100.0;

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
  t_trip_1_in := NOT healthy_1_in;
  t_trip_1(IN := t_trip_1_in, PT := 1, TMR_IN := 0, Q => t_trip_1_q, ET => t_trip_1_et, ErrCode => dfb_err);
  t_rst_1_in := healthy_1_in;
  t_rst_1(IN := t_rst_1_in, PT := 5, TMR_IN := 1, Q => t_rst_1_q, ET => t_rst_1_et, ErrCode => dfb_err);
  IF t_trip_1_q THEN
    tripped_1 := TRUE;
  ELSIF t_rst_1_q THEN
    tripped_1 := FALSE;
  END_IF;

  t_trip_2_in := NOT healthy_2_in;
  t_trip_2(IN := t_trip_2_in, PT := 1, TMR_IN := 2, Q => t_trip_2_q, ET => t_trip_2_et, ErrCode => dfb_err);
  t_rst_2_in := healthy_2_in;
  t_rst_2(IN := t_rst_2_in, PT := 5, TMR_IN := 3, Q => t_rst_2_q, ET => t_rst_2_et, ErrCode => dfb_err);
  IF t_trip_2_q THEN
    tripped_2 := TRUE;
  ELSIF t_rst_2_q THEN
    tripped_2 := FALSE;
  END_IF;

  t_trip_3_in := NOT healthy_3_in;
  t_trip_3(IN := t_trip_3_in, PT := 1, TMR_IN := 4, Q => t_trip_3_q, ET => t_trip_3_et, ErrCode => dfb_err);
  t_rst_3_in := healthy_3_in;
  t_rst_3(IN := t_rst_3_in, PT := 5, TMR_IN := 5, Q => t_rst_3_q, ET => t_rst_3_et, ErrCode => dfb_err);
  IF t_trip_3_q THEN
    tripped_3 := TRUE;
  ELSIF t_rst_3_q THEN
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
  t_lvl_low_in := NOT level_in;
  t_lvl_low(IN := t_lvl_low_in, PT := 1, TMR_IN := 6, Q => t_lvl_low_q, ET => t_lvl_low_et, ErrCode => dfb_err);
  t_lvl_ok_in := level_in;
  t_lvl_ok(IN := t_lvl_ok_in, PT := 12, TMR_IN := 7, Q => t_lvl_ok_q, ET => t_lvl_ok_et, ErrCode => dfb_err);
  IF t_lvl_low_q THEN
    low_water := TRUE;
  ELSIF t_lvl_ok_q THEN
    low_water := FALSE;
  END_IF;

  (* 5c. Pressure sensor fault: < 3.6 mA (180 counts) or > 20.8 mA (1040 counts), with 500 ms power-up grace *)
  t_boot_grace_in := TRUE;
  t_boot_grace(IN := t_boot_grace_in, PT := 5, TMR_IN := 10, Q => t_boot_grace_q, ET => t_boot_grace_et, ErrCode => dfb_err);
  sens_bad_now := (pressure_raw < 180) OR (pressure_raw > 1040);
  p_jump_bad := ((p_bar - p_prev) > 0.25) OR ((p_prev - p_bar) > 0.25);
  IF NOT sens_bad_now THEN
    p_prev := p_bar;
  END_IF;

  t_sens_bad_in := sens_bad_now AND t_boot_grace_q;
  t_sens_bad(IN := t_sens_bad_in, PT := 2, TMR_IN := 8, Q => t_sens_bad_q, ET => t_sens_bad_et, ErrCode => dfb_err);
  t_sens_ok_in := NOT sens_bad_now;
  t_sens_ok(IN := t_sens_ok_in, PT := 10, TMR_IN := 9, Q => t_sens_ok_q, ET => t_sens_ok_et, ErrCode => dfb_err);
  IF t_sens_bad_q THEN
    sensor_fault := TRUE;
  ELSIF t_sens_ok_q THEN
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
    t_sample_in := TRUE;
    t_sample(IN := t_sample_in, PT := 2, TMR_IN := 16, Q => t_sample_q, ET => t_sample_et, ErrCode => dfb_err);
    IF t_sample_q THEN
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
      t_sample_in := FALSE;
      t_sample(IN := t_sample_in, PT := 2, TMR_IN := 16, Q => t_sample_q, ET => t_sample_et, ErrCode => dfb_err);
    END_IF;
  END_IF;
  dp_2s := p_bar - p_h9;
  dp_1s := p_bar - p_h4;
  rising_ok := (dp_1s >= 0.015) OR ((dp_2s >= 0.04) AND (dp_1s >= 0.005));
  rising_fast := (dp_1s >= 0.04) OR ((dp_2s >= 0.09) AND (dp_1s >= 0.02));

  (* 7. Update pump protection & gap timers (reset TON immediately when Q fires) *)
  t_stagger_in := stagger_busy;
  t_stagger(IN := t_stagger_in, PT := 22, TMR_IN := 11, Q => t_stagger_q, ET => t_stagger_et, ErrCode => dfb_err);
  IF t_stagger_q THEN
    stagger_busy := FALSE;
    t_stagger_in := FALSE;
    t_stagger(IN := t_stagger_in, PT := 22, TMR_IN := 11, Q => t_stagger_q, ET => t_stagger_et, ErrCode => dfb_err);
  END_IF;

  t_stop_gap_in := stop_busy;
  t_stop_gap(IN := t_stop_gap_in, PT := 4, TMR_IN := 12, Q => t_stop_gap_q, ET => t_stop_gap_et, ErrCode => dfb_err);
  IF t_stop_gap_q THEN
    stop_busy := FALSE;
    t_stop_gap_in := FALSE;
    t_stop_gap(IN := t_stop_gap_in, PT := 4, TMR_IN := 12, Q => t_stop_gap_q, ET => t_stop_gap_et, ErrCode => dfb_err);
  END_IF;

  t_lock_1_in := lock_1;
  t_lock_1(IN := t_lock_1_in, PT := 602, TMR_IN := 13, Q => t_lock_1_q, ET => t_lock_1_et, ErrCode => dfb_err);
  IF t_lock_1_q THEN
    lock_1 := FALSE;
    t_lock_1_in := FALSE;
    t_lock_1(IN := t_lock_1_in, PT := 602, TMR_IN := 13, Q => t_lock_1_q, ET => t_lock_1_et, ErrCode => dfb_err);
  END_IF;

  t_lock_2_in := lock_2;
  t_lock_2(IN := t_lock_2_in, PT := 602, TMR_IN := 14, Q => t_lock_2_q, ET => t_lock_2_et, ErrCode => dfb_err);
  IF t_lock_2_q THEN
    lock_2 := FALSE;
    t_lock_2_in := FALSE;
    t_lock_2(IN := t_lock_2_in, PT := 602, TMR_IN := 14, Q => t_lock_2_q, ET => t_lock_2_et, ErrCode => dfb_err);
  END_IF;

  t_lock_3_in := lock_3;
  t_lock_3(IN := t_lock_3_in, PT := 602, TMR_IN := 15, Q => t_lock_3_q, ET => t_lock_3_et, ErrCode => dfb_err);
  IF t_lock_3_q THEN
    lock_3 := FALSE;
    t_lock_3_in := FALSE;
    t_lock_3(IN := t_lock_3_in, PT := 602, TMR_IN := 15, Q => t_lock_3_q, ET => t_lock_3_et, ErrCode => dfb_err);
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
  t_start_ok_in := ok_to_add;
  t_start_ok(IN := t_start_ok_in, PT := 1, TMR_IN := 17, Q => t_start_ok_q, ET => t_start_ok_et, ErrCode => dfb_err);
  IF t_start_ok_q THEN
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
      t_lock_1_in := FALSE;
      t_lock_1(IN := t_lock_1_in, PT := 602, TMR_IN := 13, Q => t_lock_1_q, ET => t_lock_1_et, ErrCode => dfb_err);
      lock_1 := TRUE;
      since_start_1 := 0.0;
      stagger_busy := TRUE;
      t_start_ok_in := FALSE;
      t_start_ok(IN := t_start_ok_in, PT := 1, TMR_IN := 17, Q => t_start_ok_q, ET => t_start_ok_et, ErrCode => dfb_err);
      IF run_cnt = 0 THEN
        lead_idx := 1;
      END_IF;
    ELSIF pick = 1 THEN
      cmd_2 := TRUE;
      t_lock_2_in := FALSE;
      t_lock_2(IN := t_lock_2_in, PT := 602, TMR_IN := 14, Q => t_lock_2_q, ET => t_lock_2_et, ErrCode => dfb_err);
      lock_2 := TRUE;
      since_start_2 := 0.0;
      stagger_busy := TRUE;
      t_start_ok_in := FALSE;
      t_start_ok(IN := t_start_ok_in, PT := 1, TMR_IN := 17, Q => t_start_ok_q, ET => t_start_ok_et, ErrCode => dfb_err);
      IF run_cnt = 0 THEN
        lead_idx := 2;
      END_IF;
    ELSIF pick = 2 THEN
      cmd_3 := TRUE;
      t_lock_3_in := FALSE;
      t_lock_3(IN := t_lock_3_in, PT := 602, TMR_IN := 15, Q => t_lock_3_q, ET => t_lock_3_et, ErrCode => dfb_err);
      lock_3 := TRUE;
      since_start_3 := 0.0;
      stagger_busy := TRUE;
      t_start_ok_in := FALSE;
      t_start_ok(IN := t_start_ok_in, PT := 1, TMR_IN := 17, Q => t_start_ok_q, ET => t_start_ok_et, ErrCode => dfb_err);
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
