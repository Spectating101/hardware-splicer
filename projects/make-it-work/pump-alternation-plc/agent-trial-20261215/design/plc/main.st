(* Three-pump alternating pressure control panel - IEC 61131-3 SFC            *)
(* Target PLC: Delta DVP20EX200R (ISPSoft SFC / matiec compatible)            *)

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

    hmi_set_p    AT %MW408 : INT;
    hmi_use_p    AT %MW409 : INT;
  END_VAR

  VAR
    init_done    : BOOL;
    startup_ok   : BOOL;
    t_powerup    : TON;
    t_boot       : TON;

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
    t_lock_1     : TON;
    t_lock_2     : TON;
    t_lock_3     : TON;

    (* Pressure & rate-of-change tracking (200 ms rolling shift register, 2.0 s window) *)
    hist_init    : BOOL;
    set_cbar     : INT;
    p_set        : REAL;
    p_bar        : REAL;
    p_abs        : REAL;
    dp_req       : REAL;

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
    dp_1s        : REAL;
    dp_need      : REAL;
    t_sample     : TON;

    (* Staging thresholds & assist timer *)
    p_on_1       : REAL;
    p_on_2       : REAL;
    p_on_3       : REAL;
    p_off_3      : REAL;
    p_off_2      : REAL;
    p_off_1      : REAL;
    p_emerg_hi   : REAL;
    t_assist     : TON;

    (* Scratch variables *)
    run_cnt      : INT;
    cand         : INT;
    pick         : INT;
    i            : INT;
    ok_to_add    : BOOL;
    rising_hold  : BOOL;
    any_unlocked : BOOL;
    max_age      : REAL;
    stop_pick    : INT;
    sens_bad_now : BOOL;
  END_VAR

  (* ==================== SFC STATE MACHINE ==================== *)

  INITIAL_STEP S_INIT:
    A_INIT(N);
  END_STEP

  TRANSITION FROM S_INIT TO S_STANDBY :=
    init_done;
  END_TRANSITION

  STEP S_STANDBY:
    A_SCAN(N);
  END_STEP

  TRANSITION FROM S_STANDBY TO S_FAULT :=
    low_water OR sensor_fault;
  END_TRANSITION

  TRANSITION FROM S_STANDBY TO S_RUNNING :=
    (NOT low_water) AND (NOT sensor_fault) AND (cmd_1 OR cmd_2 OR cmd_3);
  END_TRANSITION

  STEP S_RUNNING:
    A_SCAN(N);
  END_STEP

  TRANSITION FROM S_RUNNING TO S_FAULT :=
    low_water OR sensor_fault;
  END_TRANSITION

  TRANSITION FROM S_RUNNING TO S_STANDBY :=
    (NOT low_water) AND (NOT sensor_fault) AND (NOT cmd_1) AND (NOT cmd_2) AND (NOT cmd_3);
  END_TRANSITION

  STEP S_FAULT:
    A_SCAN(N);
  END_STEP

  TRANSITION FROM S_FAULT TO S_STANDBY :=
    (NOT low_water) AND (NOT sensor_fault);
  END_TRANSITION

  (* ==================== SFC ACTIONS ==================== *)

  ACTION A_INIT:
    IF NOT init_done THEN
      init_done := TRUE;
      hist_init := FALSE;
      startup_ok := FALSE;
      lead_idx := 0;
      p_h0 := 0.0;
      p_h1 := 0.0;
      p_h2 := 0.0;
      p_h3 := 0.0;
      p_h4 := 0.0;
      p_h5 := 0.0;
      p_h6 := 0.0;
      p_h7 := 0.0;
      p_h8 := 0.0;
      p_h9 := 0.0;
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
      tripped_1 := NOT healthy_1_in;
      tripped_2 := NOT healthy_2_in;
      tripped_3 := NOT healthy_3_in;
      low_water := NOT level_in;
      sensor_fault := FALSE;
      pump_1_out := FALSE;
      pump_2_out := FALSE;
      pump_3_out := FALSE;
      alarm_out := tripped_1 OR tripped_2 OR tripped_3 OR low_water;
    END_IF;
  END_ACTION

  ACTION A_SCAN:
    (* 1. Convert pressure analog input: 4-20 mA on 250 ohm -> 1-5 V -> 200-1000 counts for 0-10 bar *)
    p_bar := (INT_TO_REAL(pressure_raw) - 200.0) / 80.0;

    (* 2. Power-up grace for transmitter stabilization and initial fill window *)
    t_powerup(IN := TRUE, PT := T#500ms);
    IF t_powerup.Q THEN
      startup_ok := TRUE;
    END_IF;
    t_boot(IN := TRUE, PT := T#25000ms);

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
    p_on_1 := p_set - 0.50;
    IF p_on_1 < 1.65 THEN
      p_on_1 := 1.65;
    END_IF;

    p_on_2 := p_on_1 - 0.08;
    IF p_on_2 < 1.50 THEN
      p_on_2 := 1.50;
    END_IF;

    p_on_3 := p_on_2 - 0.08;
    IF p_on_3 < 1.40 THEN
      p_on_3 := 1.40;
    END_IF;

    p_off_3 := p_set + 0.22;
    IF p_off_3 > 4.60 THEN
      p_off_3 := 4.60;
    END_IF;

    p_off_2 := p_set + 0.42;
    IF p_off_2 > 4.70 THEN
      p_off_2 := 4.70;
    END_IF;

    p_off_1 := p_set + 0.56;
    IF p_off_1 > 4.90 THEN
      p_off_1 := 4.90;
    END_IF;

    p_emerg_hi := p_set + 0.75;
    IF p_emerg_hi > 4.94 THEN
      p_emerg_hi := 4.94;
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

    (* 5b. Supply tank float switch: fast trip on low (<0.3s bounce), slow 3.5s recovery *)
    t_lvl_low(IN := NOT level_in, PT := T#100ms);
    t_lvl_ok(IN := level_in, PT := T#3500ms);
    IF t_lvl_low.Q THEN
      low_water := TRUE;
    ELSIF t_lvl_ok.Q THEN
      low_water := FALSE;
    END_IF;

    (* 5c. Pressure sensor out-of-range check (NAMUR NE43: < 3.6 mA = 180 counts, > 20.5 mA = 1025 counts) *)
    sens_bad_now := (pressure_raw < 180) OR (pressure_raw > 1025);
    t_sens_bad(IN := startup_ok AND sens_bad_now, PT := T#300ms);
    t_sens_ok(IN := startup_ok AND (NOT sens_bad_now), PT := T#1000ms);
    IF t_sens_bad.Q THEN
      sensor_fault := TRUE;
    ELSIF t_sens_ok.Q THEN
      sensor_fault := FALSE;
    END_IF;

    (* 6. Current running pump count & pressure trend sampling every 200 ms *)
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

    IF sensor_fault OR sens_bad_now THEN
      hist_init := FALSE;
    ELSIF NOT hist_init THEN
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
      hist_init := TRUE;
    END_IF;

    t_sample(IN := hist_init AND (NOT sens_bad_now), PT := T#200ms);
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
    dp_1s := p_bar - p_h4;
    p_abs := p_bar + 1.0;
    IF p_abs < 2.0 THEN
      p_abs := 2.0;
    END_IF;
    dp_req := 0.0018 * p_abs * p_abs;
    IF dp_req < 0.030 THEN
      dp_req := 0.030;
    END_IF;
    IF NOT t_boot.Q THEN
      dp_need := 0.0028 * p_abs * p_abs;
      IF dp_need < 0.038 THEN
        dp_need := 0.038;
      ELSIF dp_need > 0.060 THEN
        dp_need := 0.060;
      END_IF;
      IF dp_req < dp_need THEN
        dp_req := dp_need;
      END_IF;
    ELSIF p_bar < (p_set - 0.80) THEN
      dp_need := (p_set - 0.80 - p_bar) / 2.5;
      IF dp_need < 0.070 THEN
        dp_need := 0.070;
      ELSIF dp_need > 0.300 THEN
        dp_need := 0.300;
      END_IF;
      IF (run_cnt >= 2) AND (dp_need > 0.075) THEN
        dp_need := 0.075;
      END_IF;
      IF dp_req < dp_need THEN
        dp_req := dp_need;
      END_IF;
    END_IF;
    rising_hold := (dp_1s >= dp_req);

    (* 7. Update pump protection & gap timers *)
    t_stagger(IN := stagger_busy, PT := T#2060ms);
    IF t_stagger.Q THEN
      stagger_busy := FALSE;
      t_stagger(IN := FALSE, PT := T#2060ms);
    END_IF;

    t_stop_gap(IN := stop_busy, PT := T#160ms);
    IF t_stop_gap.Q THEN
      stop_busy := FALSE;
      t_stop_gap(IN := FALSE, PT := T#160ms);
    END_IF;

    t_lock_1(IN := lock_1, PT := T#60100ms);
    IF t_lock_1.Q THEN
      lock_1 := FALSE;
      t_lock_1(IN := FALSE, PT := T#60100ms);
    END_IF;

    t_lock_2(IN := lock_2, PT := T#60100ms);
    IF t_lock_2.Q THEN
      lock_2 := FALSE;
      t_lock_2(IN := FALSE, PT := T#60100ms);
    END_IF;

    t_lock_3(IN := lock_3, PT := T#60100ms);
    IF t_lock_3.Q THEN
      lock_3 := FALSE;
      t_lock_3(IN := FALSE, PT := T#60100ms);
    END_IF;

    (* 8. Main pump staging & alternation logic *)
    t_assist(IN := (NOT low_water) AND (NOT sensor_fault) AND (NOT sens_bad_now) AND (run_cnt >= 1) AND (p_bar < (p_set - 0.80)) AND (dp_1s < 0.075), PT := T#12000ms);

    IF S_FAULT.X OR low_water OR sensor_fault THEN
      cmd_1 := FALSE;
      cmd_2 := FALSE;
      cmd_3 := FALSE;
    ELSIF NOT sens_bad_now THEN
      any_unlocked :=
        ((NOT cmd_1) AND (NOT tripped_1) AND healthy_1_in AND (NOT lock_1)) OR
        ((NOT cmd_2) AND (NOT tripped_2) AND healthy_2_in AND (NOT lock_2)) OR
        ((NOT cmd_3) AND (NOT tripped_3) AND healthy_3_in AND (NOT lock_3));

      (* Emergency overpressure cut-out *)
      IF p_bar >= p_emerg_hi THEN
        cmd_1 := FALSE;
        cmd_2 := FALSE;
        cmd_3 := FALSE;

      (* Step pumps down in FIFO order (longest-running first); hold last pump up to p_emerg_hi if no idle pump is unlocked *)
      ELSIF (NOT stop_busy) AND (
        ((run_cnt >= 3) AND (p_bar >= p_off_3)) OR
        ((run_cnt = 2) AND (p_bar >= p_off_2)) OR
        ((run_cnt = 1) AND (p_bar >= p_off_1) AND any_unlocked)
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

      (* Stage pumps up strictly respecting 2.06 s stagger, 60.1 s lockout, and healthy/water OK now *)
      ELSIF (NOT stagger_busy) AND level_in THEN
        ok_to_add := FALSE;
        IF (run_cnt = 0) AND ((p_bar < p_on_1) OR ((dp_1s <= -0.25) AND (p_bar < p_set)) OR ((dp_1s <= -0.18) AND (p_bar < (p_set - 0.15)))) THEN
          ok_to_add := TRUE;
        ELSIF (run_cnt = 1) AND (p_bar < p_on_2) AND ((NOT rising_hold) OR t_assist.Q) THEN
          ok_to_add := TRUE;
        ELSIF (run_cnt = 2) AND (p_bar < p_on_3) AND ((NOT rising_hold) OR t_assist.Q) THEN
          ok_to_add := TRUE;
        END_IF;

        IF ok_to_add THEN
          pick := -1;
          FOR i := 0 TO 2 DO
            cand := (lead_idx + i) MOD 3;
            IF cand = 0 THEN
              IF (NOT cmd_1) AND (NOT tripped_1) AND healthy_1_in AND (NOT lock_1) THEN
                pick := 0;
                EXIT;
              END_IF;
            ELSIF cand = 1 THEN
              IF (NOT cmd_2) AND (NOT tripped_2) AND healthy_2_in AND (NOT lock_2) THEN
                pick := 1;
                EXIT;
              END_IF;
            ELSE
              IF (NOT cmd_3) AND (NOT tripped_3) AND healthy_3_in AND (NOT lock_3) THEN
                pick := 2;
                EXIT;
              END_IF;
            END_IF;
          END_FOR;

          IF pick = 0 THEN
            cmd_1 := TRUE;
            t_lock_1(IN := FALSE, PT := T#60100ms);
            lock_1 := TRUE;
            stagger_busy := TRUE;
            t_assist(IN := FALSE, PT := T#12000ms);
            IF run_cnt = 0 THEN
              lead_idx := 1;
            END_IF;
          ELSIF pick = 1 THEN
            cmd_2 := TRUE;
            t_lock_2(IN := FALSE, PT := T#60100ms);
            lock_2 := TRUE;
            stagger_busy := TRUE;
            t_assist(IN := FALSE, PT := T#12000ms);
            IF run_cnt = 0 THEN
              lead_idx := 2;
            END_IF;
          ELSIF pick = 2 THEN
            cmd_3 := TRUE;
            t_lock_3(IN := FALSE, PT := T#60100ms);
            lock_3 := TRUE;
            stagger_busy := TRUE;
            t_assist(IN := FALSE, PT := T#12000ms);
            IF run_cnt = 0 THEN
              lead_idx := 0;
            END_IF;
          END_IF;
        END_IF;
      END_IF;
    END_IF;

    (* 9. Update run-age counters (0.02 s per 20 ms scan) *)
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

    (* 10. Drive physical outputs *)
    pump_1_out := cmd_1;
    pump_2_out := cmd_2;
    pump_3_out := cmd_3;
    alarm_out := tripped_1 OR tripped_2 OR tripped_3 OR low_water OR sensor_fault;
  END_ACTION

END_PROGRAM

CONFIGURATION cfg
  RESOURCE res ON PLC
    TASK main_task(INTERVAL := T#20ms, PRIORITY := 0);
    PROGRAM inst WITH main_task : main;
  END_RESOURCE
END_CONFIGURATION
