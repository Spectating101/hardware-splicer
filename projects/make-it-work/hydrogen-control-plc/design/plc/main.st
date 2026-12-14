(*
 * Alkaline Hydrogen Generator Control Program (IEC 61131-3 Structured Text)
 * Target PLC: Delta DVP20EX200R + DVP06XA-E2 (4 AI / 2 AO expansion module)
 * Cyclic Task: 20 ms
 *
 * States:
 *   0 = IDLE       : Standby, rectifier off, valves closed
 *   1 = PURGE      : Circulation pump on, N2 purge open, H2/O2 vents open until air < 1%
 *   2 = RUN        : Rectifier on, warm-up <=50% below 50 C, ramp <=2%/s, 8 bar & dp<=0.3 bar
 *   3 = RAMPDOWN   : Normal STOP: ramp current to 0 at <=2%/s while holding dp<=0.3 bar
 *   4 = DEPRESS    : Depressurise H2 and O2 together <=0.5 bar/s, dp<=0.3 bar, down to <0.1 bar
 *   5 = FAULT      : Latched emergency/fault state (alarm on, rectifier off, vents depressurised)
 *)

PROGRAM main
  VAR
    (* Built-in Digital Inputs: DVP20EX200R X0..X3 *)
    di_low_low_ok  AT %IX0.0 : BOOL; (* TRUE while level > 25% low-low switch *)
    di_flow_ok     AT %IX0.1 : BOOL; (* TRUE while electrolyte flows *)
    di_start_btn   AT %IX0.2 : BOOL; (* Door Start pushbutton, NO *)
    di_stop_btn    AT %IX0.3 : BOOL; (* Door Stop pushbutton, NO *)
    di_safety_ok   AT %IX0.4 : BOOL; (* TRUE while hardwired safety latch K_SAFE is closed *)

    (* Built-in Relay Outputs: DVP20EX200R Y0..Y5 *)
    do_rect_en     AT %QX0.0 : BOOL; (* Rectifier enable *)
    do_cool_valve  AT %QX0.1 : BOOL; (* Cooling-water solenoid valve *)
    do_makeup_pump AT %QX0.2 : BOOL; (* DI water make-up dosing pump *)
    do_circ_pump   AT %QX0.3 : BOOL; (* Electrolyte circulation pump *)
    do_n2_purge    AT %QX0.4 : BOOL; (* Nitrogen purge solenoid valve *)
    do_alarm       AT %QX0.5 : BOOL; (* Common fault / alarm output *)

    (* Built-in Analog Inputs: DVP20EX200R AD0..AD3 (-10..+10 V = -2000..+2000) *)
    ai_temp_raw    AT %IW0   : INT;  (* Stack temperature: 0-100 C, 4-20 mA -> 1-5 V *)
    ai_h2p_raw     AT %IW1   : INT;  (* H2 separator pressure: 0-16 bar, 4-20 mA -> 1-5 V *)
    ai_o2p_raw     AT %IW2   : INT;  (* O2 separator pressure: 0-16 bar, 4-20 mA -> 1-5 V *)
    ai_level_raw   AT %IW3   : INT;  (* H2 separator level: 0-100%, 4-20 mA -> 1-5 V *)

    (* Expansion Analog Inputs: DVP06XA-E2 CH1..CH3 (-10..+10 V = -32000..+32000) *)
    ai_conc_raw    AT %IW4   : INT;  (* Electrolyte conc: 20-40 wt%, 4-20 mA -> 1-5 V *)
    ai_h2det_raw   AT %IW5   : INT;  (* Enclosure H2 detector: 0-100% LEL, 4-20 mA -> 1-5 V *)
    ai_hto_raw     AT %IW6   : INT;  (* H2-in-O2 analyser: 0-4%, 4-20 mA -> 1-5 V *)

    (* Built-in Analog Outputs: DVP20EX200R DA0..DA1 (-10..+10 V = -2000..+2000) *)
    ao_curr_sp     AT %QW0   : INT;  (* Rectifier current setpoint: 0-10 V = 0-200 A *)
    ao_h2_out      AT %QW1   : INT;  (* H2 outlet control valve: 0-10 V = 0-100% *)

    (* Expansion Analog Outputs: DVP06XA-E2 CH5..CH6 (-10..+10 V = -32000..+32000) *)
    ao_h2_vent     AT %QW2   : INT;  (* H2 vent control valve: 0-10 V = 0-100% *)
    ao_o2_vent     AT %QW3   : INT;  (* O2 vent control valve: 0-10 V = 0-100% *)

    (* Operator Panel (HMI) Memory Words: %MW0->D0 (unlatched), %MW1->D408 & %MW2->D409 (fixed latched D408-D599) *)
    hmi_cmd        AT %MW0   : INT;  (* D0: 1=START, 2=STOP, 3=RESET; PLC clears to 0 when taken *)
    hmi_load_set   AT %MW1   : INT;  (* D408 (latched): Requested load 0-100% *)
    hmi_load_used  AT %MW2   : INT;  (* D409 (latched): Actual load target PLC will run (min 30%) *)
  END_VAR

  VAR
    (* Scan and initialisation *)
    init_done      : BOOL := FALSE;
    state          : INT := 0;       (* 0=IDLE,1=PURGE,2=RUN,3=RAMPDOWN,4=DEPRESS,5=FAULT *)
    fault_latched  : BOOL := FALSE;
    conc_alarm     : BOOL := FALSE;
    saw_safety_ok  : BOOL := FALSE;
    safety_trip    : BOOL := FALSE;
    active_fault   : BOOL := FALSE;
    all_ai_valid   : BOOL := FALSE;
    ai_ready       : BOOL := FALSE;
    res_p_checked  : BOOL := FALSE;

    (* Scaled process variables *)
    v_temp         : REAL := 0.0;
    v_h2p          : REAL := 0.0;
    v_o2p          : REAL := 0.0;
    v_level        : REAL := 0.0;
    v_conc         : REAL := 0.0;
    v_h2det        : REAL := 0.0;
    v_hto          : REAL := 0.0;
    wire_fault     : BOOL := FALSE;

    temp_c         : REAL := 25.0;
    ph2_bar        : REAL := 0.0;
    po2_bar        : REAL := 0.0;
    level_pct      : REAL := 50.0;
    conc_wt        : REAL := 30.0;
    h2_lel         : REAL := 0.0;
    hto_pct        : REAL := 0.0;

    (* Command / button edge detection *)
    r_start        : R_TRIG;
    r_stop         : R_TRIG;
    cmd_start      : BOOL := FALSE;
    cmd_stop       : BOOL := FALSE;
    cmd_reset      : BOOL := FALSE;

    (* Current ramp & load *)
    min_load_pct   : REAL := 30.0;
    load_target_a  : REAL := 0.0;
    curr_sp_a      : REAL := 0.0;
    max_step_a     : REAL := 0.079;  (* 3.95 A/s * 0.02 s = 0.079 A (< 4.0 A/s = 2%/s) *)
    cold_cap_a     : REAL := 100.0;  (* 50% of 200 A below 50 C *)

    (* Pressure & valve control *)
    pressurised    : BOOL := FALSE;
    int_h2p        : REAL := 0.0;
    int_o2p        : REAL := 0.0;
    u_out_cmd      : REAL := 0.0;
    u_h2v_cmd      : REAL := 0.0;
    u_o2v_cmd      : REAL := 0.0;
    u_out_act      : REAL := 0.0;
    u_h2v_act      : REAL := 0.0;
    u_o2v_act      : REAL := 0.0;
    max_valve_step : REAL := 0.15;   (* Limits step change to 15% (< 30% limit) *)
    ff_out         : REAL := 0.0;
    err_p          : REAL := 0.0;
    err_dp         : REAL := 0.0;
    gain_o2        : REAL := 1.0;
    n_o2_mol       : REAL := 0.0;
    ff_o2          : REAL := 0.0;
    sqrt_ph2       : REAL := 0.5;
    sqrt_po2       : REAL := 0.5;
    u_h2v_max      : REAL := 1.0;
    u_o2v_max      : REAL := 1.0;

    (* Cooling control *)
    cool_cmd       : BOOL := FALSE;
    cool_dwell_s   : REAL := 20.0;

    (* Make-up water control *)
    pump_cmd       : BOOL := FALSE;
    pump_on_s      : REAL := 0.0;
    pump_start_lvl : REAL := 50.0;
    pump_peak_lvl  : REAL := 50.0;
    water_fail     : BOOL := FALSE;

    (* Timers *)
    tmr_ai_warmup  : TON;
    tmr_purge      : TON;
    tmr_flow_grace : TON;
    tmr_no_flow    : TON;
    flow_bad       : BOOL := FALSE;
    post_fault_dep : BOOL := FALSE;
    norm_val       : REAL := 0.0;
  END_VAR

  (* ---- 1. Read and scale all 7 analog inputs (4-20 mA across 250 ohm -> 1-5 V) ---- *)
  v_temp  := INT_TO_REAL(ai_temp_raw)  / 200.0;
  v_h2p   := INT_TO_REAL(ai_h2p_raw)   / 200.0;
  v_o2p   := INT_TO_REAL(ai_o2p_raw)   / 200.0;
  v_level := INT_TO_REAL(ai_level_raw) / 200.0;
  v_conc  := INT_TO_REAL(ai_conc_raw)  / 3200.0;
  v_h2det := INT_TO_REAL(ai_h2det_raw) / 3200.0;
  v_hto   := INT_TO_REAL(ai_hto_raw)   / 3200.0;

  (* Transmitter power-on warm-up grace (up to 5 s) and NAMUR NE43 fail-low/broken-wire check (< 3.6 mA = < 0.9 V) *)
  all_ai_valid := (v_temp  >= 0.9) AND (v_h2p   >= 0.9) AND (v_o2p >= 0.9) AND (v_level >= 0.9) AND
                  (v_conc  >= 0.9) AND (v_h2det >= 0.9) AND (v_hto >= 0.9);
  IF all_ai_valid THEN
    ai_ready := TRUE;
  END_IF;
  tmr_ai_warmup(IN := TRUE, PT := T#5s);

  wire_fault := (ai_ready OR tmr_ai_warmup.Q) AND
                ((v_temp  < 0.9) OR (v_h2p   < 0.9) OR (v_o2p < 0.9) OR (v_level < 0.9) OR
                 (v_conc  < 0.9) OR (v_h2det < 0.9) OR (v_hto < 0.9));

  norm_val  := MIN(MAX((v_temp  - 1.0) / 4.0, 0.0), 1.0);
  temp_c    := 100.0 * norm_val;

  norm_val  := MIN(MAX((v_h2p   - 1.0) / 4.0, 0.0), 1.0);
  ph2_bar   := 16.0 * norm_val;

  norm_val  := MIN(MAX((v_o2p   - 1.0) / 4.0, 0.0), 1.0);
  po2_bar   := 16.0 * norm_val;

  norm_val  := MIN(MAX((v_level - 1.0) / 4.0, 0.0), 1.0);
  level_pct := 100.0 * norm_val;

  norm_val  := MIN(MAX((v_conc  - 1.0) / 4.0, 0.0), 1.0);
  conc_wt   := 20.0 + 20.0 * norm_val;

  norm_val  := MIN(MAX((v_h2det - 1.0) / 4.0, 0.0), 1.0);
  h2_lel    := 100.0 * norm_val;

  norm_val  := MIN(MAX((v_hto   - 1.0) / 4.0, 0.0), 1.0);
  hto_pct   := 4.0 * norm_val;

  (* ---- 2. Power-up / cold-start handling ---- *)
  IF NOT init_done THEN
    init_done := TRUE;
    curr_sp_a := 0.0;
    do_rect_en := FALSE;
    do_cool_valve := FALSE;
    do_makeup_pump := FALSE;
    do_circ_pump := FALSE;
    do_n2_purge := FALSE;
    do_alarm := FALSE;
    fault_latched := FALSE;
    post_fault_dep := FALSE;
    res_p_checked := FALSE;
    saw_safety_ok := di_safety_ok;
    safety_trip := FALSE;
    state := 0;
  END_IF;

  IF (NOT res_p_checked) AND ai_ready THEN
    res_p_checked := TRUE;
    IF (state = 0) AND ((ph2_bar > 0.25) OR (po2_bar > 0.25)) THEN
      state := 4; (* Depressurise residual pressure safely after power recovery; do NOT restart *)
    END_IF;
  END_IF;

  (* ---- 3. HMI load clamping and command handling ---- *)
  hmi_load_used := REAL_TO_INT(MIN(MAX(INT_TO_REAL(hmi_load_set), min_load_pct), 100.0));

  r_start(CLK := di_start_btn);
  r_stop(CLK := di_stop_btn);
  cmd_start := r_start.Q;
  cmd_stop  := r_stop.Q;
  cmd_reset := FALSE;

  IF hmi_cmd = 1 THEN
    cmd_start := TRUE;
    hmi_cmd := 0;
  ELSIF hmi_cmd = 2 THEN
    cmd_stop := TRUE;
    hmi_cmd := 0;
  ELSIF hmi_cmd = 3 THEN
    cmd_reset := TRUE;
    hmi_cmd := 0;
  ELSIF hmi_cmd <> 0 THEN
    hmi_cmd := 0;
  END_IF;

  (* ---- 4. Safety & process fault evaluation ---- *)
  tmr_flow_grace(IN := do_circ_pump, PT := T#500ms);
  tmr_no_flow(IN := do_circ_pump AND tmr_flow_grace.Q AND (NOT di_flow_ok), PT := T#200ms);
  flow_bad := tmr_no_flow.Q;

  (* Concentration outside 28-33 wt% triggers alarm once transmitters are online *)
  conc_alarm := (ai_ready OR tmr_ai_warmup.Q) AND (v_conc >= 0.9) AND ((conc_wt < 28.0) OR (conc_wt > 33.0));

  IF di_safety_ok THEN
    saw_safety_ok := TRUE;
  END_IF;
  safety_trip := (NOT di_safety_ok) AND (saw_safety_ok OR (state = 1) OR (state = 2) OR (state = 3));

  (* Immediate emergency trips: wire/fail-low fault, safety loop open, H2 LEL >=25%, HTO >=1.95%, overtemp >=81 C, no flow, low-low level *)
  active_fault := wire_fault OR
                  safety_trip OR
                  (h2_lel >= 25.0) OR
                  (hto_pct >= 1.95) OR
                  (temp_c >= 81.0) OR
                  flow_bad OR
                  (NOT di_low_low_ok) OR
                  ((ai_ready OR tmr_ai_warmup.Q) AND (level_pct <= 25.0));

  IF active_fault THEN
    IF state <> 5 THEN
      post_fault_dep := TRUE;
    END_IF;
    fault_latched := TRUE;
    state := 5;
    curr_sp_a := 0.0;
    do_rect_en := FALSE;
    do_cool_valve := FALSE;
    do_makeup_pump := FALSE;
    do_n2_purge := FALSE;
    IF flow_bad THEN
      do_circ_pump := FALSE;
    END_IF;
  ELSIF cmd_reset AND (state = 5) THEN
    fault_latched := FALSE;
    water_fail := FALSE;
    IF post_fault_dep AND ((ph2_bar > 0.10) OR (po2_bar > 0.10)) THEN
      post_fault_dep := FALSE;
      state := 4; (* Finish depressurising smoothly before returning to IDLE *)
    ELSE
      post_fault_dep := FALSE;
      u_h2v_cmd := 0.0;
      u_o2v_cmd := 0.0;
      do_circ_pump := FALSE;
      state := 0;
    END_IF;
  END_IF;

  (* ---- 5. Make-up water pump & water-failure detection ---- *)
  IF (state = 1) OR (state = 2) OR (state = 3) THEN
    IF NOT pump_cmd THEN
      IF (NOT fault_latched) AND (NOT water_fail) AND (level_pct <= 46.0) THEN
        pump_cmd := TRUE;
        pump_on_s := 0.0;
        pump_start_lvl := level_pct;
        pump_peak_lvl := level_pct;
      END_IF;
    ELSE
      pump_on_s := pump_on_s + 0.02;
      pump_peak_lvl := MAX(pump_peak_lvl, level_pct);
      (* Hard 50 s cap (< 60 s limit) or level reached target 60% *)
      IF (level_pct >= 60.0) OR (pump_on_s >= 50.0) THEN
        pump_cmd := FALSE;
        pump_on_s := 0.0;
      (* If level drops mid-fill or fails to rise after 10 s of pumping, water supply failed *)
      ELSIF (level_pct < pump_peak_lvl - 0.8) OR
            ((pump_on_s >= 10.0) AND (level_pct <= pump_start_lvl + 0.3)) THEN
        pump_cmd := FALSE;
        pump_on_s := 0.0;
        water_fail := TRUE;
        fault_latched := TRUE;
        IF (state = 2) THEN
          state := 3; (* Orderly ramp down *)
        ELSIF (state = 1) THEN
          post_fault_dep := TRUE;
          state := 5;
        END_IF;
      END_IF;
    END_IF;
  ELSE
    pump_cmd := FALSE;
    pump_on_s := 0.0;
  END_IF;
  do_makeup_pump := pump_cmd AND (NOT wire_fault) AND di_low_low_ok AND di_safety_ok;

  (* ---- 6. State Machine ---- *)
  tmr_purge(IN := (state = 1), PT := T#30s);

  CASE state OF
    0: (* IDLE *)
      do_rect_en := FALSE;
      do_circ_pump := FALSE;
      do_n2_purge := FALSE;
      do_cool_valve := FALSE;
      curr_sp_a := 0.0;
      pressurised := FALSE;
      int_h2p := 0.0;
      int_o2p := 0.0;
      u_out_cmd := 0.0;
      u_h2v_cmd := 0.0;
      u_o2v_cmd := 0.0;

      IF cmd_start AND ai_ready AND di_safety_ok AND (NOT fault_latched) AND di_low_low_ok AND
         (level_pct >= 40.0) AND (level_pct <= 80.0) THEN
        state := 1;
        do_circ_pump := TRUE;
      END_IF;

    1: (* PURGE *)
      do_rect_en := FALSE;
      do_circ_pump := TRUE;
      do_n2_purge := TRUE;
      do_cool_valve := FALSE;
      curr_sp_a := 0.0;
      u_out_cmd := 0.0;
      u_h2v_cmd := 1.0;
      u_o2v_cmd := 1.0;

      IF cmd_stop THEN
        do_n2_purge := FALSE;
        state := 4;
      ELSIF tmr_purge.Q THEN
        do_n2_purge := FALSE;
        pressurised := FALSE;
        int_h2p := 0.0;
        int_o2p := 0.0;
        u_h2v_cmd := 0.0;
        u_o2v_cmd := 0.0;
        state := 2;
      END_IF;

    2: (* RUN *)
      do_circ_pump := TRUE;
      do_n2_purge := FALSE;
      do_rect_en := TRUE;

      (* Current setpoint ramping (<= 3.9 A/s) with cold-stack cap <= 100 A below 50 C *)
      load_target_a := 2.0 * INT_TO_REAL(hmi_load_used);
      IF temp_c < 50.0 THEN
        load_target_a := MIN(load_target_a, cold_cap_a);
      END_IF;
      IF curr_sp_a < load_target_a THEN
        curr_sp_a := MIN(curr_sp_a + max_step_a, load_target_a);
      ELSIF curr_sp_a > load_target_a THEN
        curr_sp_a := MAX(curr_sp_a - max_step_a, load_target_a);
      END_IF;

      (* H2 pressure control: closed outlet while pressurising to 7.85 bar, then PI at 8.0 bar *)
      IF NOT pressurised THEN
        u_out_cmd := 0.0;
        IF ph2_bar >= 7.85 THEN
          pressurised := TRUE;
          int_h2p := 0.0;
        END_IF;
      ELSE
        ff_out := 0.5 * (curr_sp_a / 200.0);
        err_p := ph2_bar - 8.0;
        u_out_cmd := ff_out + 1.0 * err_p + 0.15 * int_h2p;
        IF ((u_out_cmd > 0.0) AND (u_out_cmd < 1.0)) OR
           ((u_out_cmd <= 0.0) AND (err_p > 0.0)) OR
           ((u_out_cmd >= 1.0) AND (err_p < 0.0)) THEN
          int_h2p := MIN(MAX(int_h2p + err_p * 0.02, -3.0), 3.0);
        END_IF;
        u_out_cmd := MIN(MAX(u_out_cmd, 0.0), 1.0);
      END_IF;

      (* Safety overpressure assist via H2 vent above 8.7 bar *)
      IF ph2_bar > 8.7 THEN
        u_h2v_cmd := MIN(MAX((ph2_bar - 8.7) * 0.8, 0.0), 0.6);
      ELSE
        u_h2v_cmd := 0.0;
      END_IF;

      (* O2 pressure tracking: hold within 0.3 bar of H2 *)
      sqrt_po2 := SQRT(MAX(po2_bar, 0.25));
      gain_o2 := 1.0 / (0.2516 * sqrt_po2);
      n_o2_mol := 0.000031093 * curr_sp_a;
      IF pressurised THEN
        ff_o2 := n_o2_mol / (0.0075 * sqrt_po2);
      ELSE
        ff_o2 := 0.055 * n_o2_mol / (0.0075 * sqrt_po2);
      END_IF;
      err_dp := po2_bar - ph2_bar;
      u_o2v_cmd := ff_o2 + (0.50 * gain_o2) * err_dp + (0.08 * gain_o2) * int_o2p;
      IF ((u_o2v_cmd > 0.0) AND (u_o2v_cmd < 1.0)) OR
         ((u_o2v_cmd <= 0.0) AND (err_dp > 0.0)) OR
         ((u_o2v_cmd >= 1.0) AND (err_dp < 0.0)) THEN
        int_o2p := MIN(MAX(int_o2p + err_dp * 0.02, -0.5), 0.5);
      END_IF;
      u_o2v_cmd := MIN(MAX(u_o2v_cmd, 0.0), 1.0);

      IF cmd_stop THEN
        state := 3;
      END_IF;

    3: (* RAMPDOWN - orderly stop before depressurisation *)
      do_circ_pump := TRUE;
      do_n2_purge := FALSE;
      do_rect_en := TRUE;

      IF curr_sp_a > 0.0 THEN
        curr_sp_a := MAX(curr_sp_a - max_step_a, 0.0);
      END_IF;

      (* Keep H2 at ~8 bar while current decays, O2 tracking H2 *)
      IF pressurised AND (ph2_bar > 4.2) THEN
        ff_out := 0.5 * (curr_sp_a / 200.0);
        err_p := ph2_bar - 8.0;
        u_out_cmd := MIN(MAX(ff_out + 1.0 * err_p + 0.15 * int_h2p, 0.0), 1.0);
      ELSE
        u_out_cmd := 0.0;
      END_IF;
      u_h2v_cmd := 0.0;

      sqrt_po2 := SQRT(MAX(po2_bar, 0.25));
      gain_o2 := 1.0 / (0.2516 * sqrt_po2);
      n_o2_mol := 0.000031093 * curr_sp_a;
      ff_o2 := n_o2_mol / (0.0075 * sqrt_po2);
      err_dp := po2_bar - ph2_bar;
      u_o2v_cmd := MIN(MAX(ff_o2 + (0.50 * gain_o2) * err_dp + (0.08 * gain_o2) * int_o2p, 0.0), 1.0);

      IF curr_sp_a <= 0.05 THEN
        curr_sp_a := 0.0;
        do_rect_en := FALSE;
        u_out_cmd := 0.0;
        state := 4;
      END_IF;

    4: (* DEPRESS - controlled depressurisation <= 0.5 bar/s, dp <= 0.3 bar *)
      do_rect_en := FALSE;
      do_n2_purge := FALSE;
      curr_sp_a := 0.0;
      u_out_cmd := 0.0;

      IF (ph2_bar <= 0.15) AND (po2_bar <= 0.15) THEN
        u_h2v_cmd := 1.0;
        u_o2v_cmd := 1.0;
        IF (ph2_bar <= 0.05) AND (po2_bar <= 0.05) THEN
          u_h2v_cmd := 0.0;
          u_o2v_cmd := 0.0;
          do_circ_pump := FALSE;
          IF fault_latched THEN
            post_fault_dep := FALSE;
            state := 5;
          ELSE
            state := 0;
          END_IF;
        END_IF;
      ELSE
        sqrt_ph2 := SQRT(MAX(ph2_bar, 0.25));
        sqrt_po2 := SQRT(MAX(po2_bar, 0.25));
        u_h2v_max := MIN(0.43 / (0.1900 * sqrt_ph2), 1.0);
        u_o2v_max := MIN(0.46 / (0.2516 * sqrt_po2), 1.0);
        gain_o2   := 1.0 / (0.2516 * sqrt_po2);

        u_h2v_cmd := MIN(MAX(0.35 / (0.1900 * sqrt_ph2), 0.0), u_h2v_max);
        err_dp    := po2_bar - ph2_bar;
        u_o2v_cmd := MIN(MAX(0.35 / (0.2516 * sqrt_po2) + (0.50 * gain_o2) * err_dp, 0.0), u_o2v_max);
      END_IF;

    5: (* FAULT - latched emergency state *)
      do_rect_en := FALSE;
      do_n2_purge := FALSE;
      do_cool_valve := FALSE;
      do_makeup_pump := FALSE;
      curr_sp_a := 0.0;
      u_out_cmd := 0.0;

      IF wire_fault AND ((v_h2p < 0.9) OR (v_o2p < 0.9)) THEN
        (* One or both pressure transmitters broken: open vents conservatively *)
        IF v_h2p >= 0.9 THEN
          sqrt_ph2 := SQRT(MAX(ph2_bar, 0.25));
          u_h2v_cmd := MIN(0.35 / (0.1900 * sqrt_ph2), 1.0);
          u_o2v_cmd := MIN(0.35 / (0.2516 * sqrt_ph2), 1.0);
        ELSIF v_o2p >= 0.9 THEN
          sqrt_po2 := SQRT(MAX(po2_bar, 0.25));
          u_h2v_cmd := MIN(0.35 / (0.1900 * sqrt_po2), 1.0);
          u_o2v_cmd := MIN(0.35 / (0.2516 * sqrt_po2), 1.0);
        ELSE
          u_h2v_cmd := 0.55;
          u_o2v_cmd := 0.42;
        END_IF;
      ELSIF post_fault_dep THEN
        IF (ph2_bar <= 0.10) AND (po2_bar <= 0.10) THEN
          u_h2v_cmd := 0.0;
          u_o2v_cmd := 0.0;
          do_circ_pump := FALSE;
          post_fault_dep := FALSE;
        ELSE
          sqrt_ph2 := SQRT(MAX(ph2_bar, 0.25));
          sqrt_po2 := SQRT(MAX(po2_bar, 0.25));
          u_h2v_max := MIN(0.43 / (0.1900 * sqrt_ph2), 1.0);
          u_o2v_max := MIN(0.46 / (0.2516 * sqrt_po2), 1.0);
          gain_o2   := 1.0 / (0.2516 * sqrt_po2);
          u_h2v_cmd := MIN(MAX(0.35 / (0.1900 * sqrt_ph2), 0.0), u_h2v_max);
          err_dp    := po2_bar - ph2_bar;
          u_o2v_cmd := MIN(MAX(0.35 / (0.2516 * sqrt_po2) + (0.50 * gain_o2) * err_dp, 0.0), u_o2v_max);
        END_IF;
      ELSE
        u_h2v_cmd := 0.0;
        u_o2v_cmd := 0.0;
        do_circ_pump := FALSE;
      END_IF;
  END_CASE;

  (* ---- 7. Cooling solenoid control (64..72 C hysteresis, min 11 s dwell <= 6 ops/min) ---- *)
  cool_dwell_s := cool_dwell_s + 0.02;
  IF (state = 2) OR (state = 3) THEN
    IF NOT cool_cmd THEN
      IF (temp_c >= 72.0) AND ((cool_dwell_s >= 11.0) OR (temp_c >= 79.0)) THEN
        cool_cmd := TRUE;
        cool_dwell_s := 0.0;
      END_IF;
    ELSE
      IF (temp_c <= 64.0) AND (cool_dwell_s >= 11.0) THEN
        cool_cmd := FALSE;
        cool_dwell_s := 0.0;
      END_IF;
    END_IF;
    do_cool_valve := cool_cmd AND di_flow_ok;
  ELSE
    cool_cmd := FALSE;
    do_cool_valve := FALSE;
  END_IF;

  (* ---- 8. Alarm output ---- *)
  do_alarm := fault_latched OR conc_alarm OR safety_trip;

  (* ---- 9. Valve slew-rate limiter (<= 0.15/step) & Analog Output Scaling ---- *)
  IF u_out_cmd > u_out_act + max_valve_step THEN
    u_out_act := u_out_act + max_valve_step;
  ELSIF u_out_cmd < u_out_act - max_valve_step THEN
    u_out_act := u_out_act - max_valve_step;
  ELSE
    u_out_act := u_out_cmd;
  END_IF;

  IF u_h2v_cmd > u_h2v_act + max_valve_step THEN
    u_h2v_act := u_h2v_act + max_valve_step;
  ELSIF u_h2v_cmd < u_h2v_act - max_valve_step THEN
    u_h2v_act := u_h2v_act - max_valve_step;
  ELSE
    u_h2v_act := u_h2v_cmd;
  END_IF;

  IF u_o2v_cmd > u_o2v_act + max_valve_step THEN
    u_o2v_act := u_o2v_act + max_valve_step;
  ELSIF u_o2v_cmd < u_o2v_act - max_valve_step THEN
    u_o2v_act := u_o2v_act - max_valve_step;
  ELSE
    u_o2v_act := u_o2v_cmd;
  END_IF;

  ao_curr_sp := REAL_TO_INT(MIN(MAX(curr_sp_a / 200.0, 0.0), 1.0) * 2000.0);
  ao_h2_out  := REAL_TO_INT(MIN(MAX(u_out_act, 0.0), 1.0) * 2000.0);
  ao_h2_vent := REAL_TO_INT(MIN(MAX(u_h2v_act, 0.0), 1.0) * 32000.0);
  ao_o2_vent := REAL_TO_INT(MIN(MAX(u_o2v_act, 0.0), 1.0) * 32000.0);
END_PROGRAM

CONFIGURATION cfg
  RESOURCE res ON PLC
    TASK main_task(INTERVAL := T#20ms, PRIORITY := 0);
    PROGRAM inst WITH main_task : main;
  END_RESOURCE
END_CONFIGURATION
