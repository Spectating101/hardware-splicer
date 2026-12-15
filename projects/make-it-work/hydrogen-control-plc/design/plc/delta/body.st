  (* ---- 1. Read and scale all 7 analog inputs (4-20 mA across 250 ohm -> 1-5 V) ---- *)
  FLT(ai_temp_raw, hs_t1);
  v_temp  := hs_t1  / 200.0;
  FLT(ai_h2p_raw, hs_t2);
  v_h2p   := hs_t2   / 200.0;
  FLT(ai_o2p_raw, hs_t3);
  v_o2p   := hs_t3   / 3200.0;
  FLT(ai_level_raw, hs_t4);
  v_level := hs_t4 / 3200.0;
  FLT(ai_conc_raw, hs_t5);
  v_conc  := hs_t5  / 3200.0;
  FLT(ai_h2det_raw, hs_t6);
  v_h2det := hs_t6 / 3200.0;
  FLT(ai_hto_raw, hs_t7);
  v_hto   := hs_t7   / 3200.0;

  (* Transmitter power-on warm-up grace (up to 5 s) and NAMUR NE43 out-of-range check (< 3.68 mA = < 0.92 V, > 20.8 mA = > 5.20 V) *)
  h2p_ok := (v_h2p >= 0.92) AND (v_h2p <= 5.20);
  o2p_ok := (v_o2p >= 0.92) AND (v_o2p <= 5.20);
  all_ai_valid := (v_temp  >= 0.92) AND (v_temp  <= 5.20) AND
                  h2p_ok AND
                  o2p_ok AND
                  (v_level >= 0.92) AND (v_level <= 5.20) AND
                  (v_conc  >= 0.92) AND (v_conc  <= 5.20) AND
                  (v_h2det >= 0.92) AND (v_h2det <= 5.20) AND
                  (v_hto   >= 0.92) AND (v_hto   <= 5.20);
  IF all_ai_valid THEN
    ai_ready := TRUE;
  END_IF;
  tmr_ai_warmup_in := TRUE;
  tmr_ai_warmup(IN := tmr_ai_warmup_in, PT := 50, TMR_IN := T0, Q => tmr_ai_warmup_q, ET => tmr_ai_warmup_et, ErrCode => dfb_err);
  ai_online := ai_ready OR tmr_ai_warmup_q;

  wire_fault := ai_online AND (NOT all_ai_valid);

  hs_t8 := (v_temp  - 1.0) / 4.0;
  IF 0.0 > hs_t8 THEN
    hs_t8 := 0.0;
  END_IF;
  hs_t9 := hs_t8;
  IF 1.0 < hs_t9 THEN
    hs_t9 := 1.0;
  END_IF;
  norm_val  := hs_t9;
  temp_c    := 100.0 * norm_val;

  hs_t10 := (v_h2p   - 1.0) / 4.0;
  IF 0.0 > hs_t10 THEN
    hs_t10 := 0.0;
  END_IF;
  hs_t11 := hs_t10;
  IF 1.0 < hs_t11 THEN
    hs_t11 := 1.0;
  END_IF;
  norm_val  := hs_t11;
  ph2_bar   := 16.0 * norm_val;

  hs_t12 := (v_o2p   - 1.0) / 4.0;
  IF 0.0 > hs_t12 THEN
    hs_t12 := 0.0;
  END_IF;
  hs_t13 := hs_t12;
  IF 1.0 < hs_t13 THEN
    hs_t13 := 1.0;
  END_IF;
  norm_val  := hs_t13;
  po2_bar   := 16.0 * norm_val;

  hs_t14 := (v_level - 1.0) / 4.0;
  IF 0.0 > hs_t14 THEN
    hs_t14 := 0.0;
  END_IF;
  hs_t15 := hs_t14;
  IF 1.0 < hs_t15 THEN
    hs_t15 := 1.0;
  END_IF;
  norm_val  := hs_t15;
  level_pct := 100.0 * norm_val;

  hs_t16 := (v_conc  - 1.0) / 4.0;
  IF 0.0 > hs_t16 THEN
    hs_t16 := 0.0;
  END_IF;
  hs_t17 := hs_t16;
  IF 1.0 < hs_t17 THEN
    hs_t17 := 1.0;
  END_IF;
  norm_val  := hs_t17;
  conc_wt   := 20.0 + 20.0 * norm_val;

  hs_t18 := (v_h2det - 1.0) / 4.0;
  IF 0.0 > hs_t18 THEN
    hs_t18 := 0.0;
  END_IF;
  hs_t19 := hs_t18;
  IF 1.0 < hs_t19 THEN
    hs_t19 := 1.0;
  END_IF;
  norm_val  := hs_t19;
  h2_lel    := 100.0 * norm_val;

  hs_t20 := (v_hto   - 1.0) / 4.0;
  IF 0.0 > hs_t20 THEN
    hs_t20 := 0.0;
  END_IF;
  hs_t21 := hs_t20;
  IF 1.0 < hs_t21 THEN
    hs_t21 := 1.0;
  END_IF;
  norm_val  := hs_t21;
  hto_pct   := 4.0 * norm_val;

  (* ---- 2. Power-up / cold-start handling & retained configuration ---- *)
  IF NOT init_done THEN
    init_done := TRUE;
    hmi_cmd := 0;
    IF cfg_magic <> 23041 THEN
      cfg_min_load_pct := 30;
      cfg_i_max_a      := 200;
      cfg_ramp_x100    := 197;
      cfg_cold_t_x10   := 500;
      cfg_cold_cap_pct := 50;
      cfg_cool_on_x10  := 720;
      cfg_cool_off_x10 := 640;
      cfg_cool_dwl_x10 := 110;
      cfg_overtemp_x10 := 810;
      cfg_purge_s      := 30;
      cfg_p_h2_sp_x100 := 800;
      cfg_p_press_x100 := 785;
      cfg_p_rel_x100   := 870;
      cfg_dep_rate_x100 := 35;
      cfg_dep_max_x100 := 43;
      cfg_lvl_on_x10   := 460;
      cfg_lvl_off_x10  := 600;
      cfg_lvl_ll_x10   := 250;
      cfg_pump_max_s   := 50;
      cfg_conc_min_x10 := 280;
      cfg_conc_max_x10 := 330;
      cfg_h2_trip_x10  := 250;
      cfg_hto_trip_x100 := 195;
      cfg_blind_dep_s  := 55;
      cfg_magic        := 23041;
    END_IF;
    IF cfg_blind_dep_s <= 0 THEN
      cfg_blind_dep_s := 55;
    END_IF;

    curr_sp_a := 0.0;
    do_rect_en := FALSE;
    do_cool_valve := FALSE;
    do_makeup_pump := FALSE;
    do_circ_pump := FALSE;
    do_n2_purge := FALSE;
    do_alarm := FALSE;
    fault_latched := FALSE;
    post_fault_dep := FALSE;
    saw_safety_ok := di_safety_ok;
    safety_trip := FALSE;
    ph2_prev := ph2_bar;
    po2_prev := po2_bar;
    h2p_was_ok := h2p_ok;
    o2p_was_ok := o2p_ok;
    dpdt_h2 := 0.0;
    dpdt_o2 := 0.0;
    dep_rate_int := 0.0;
    dep_dp_int := 0.0;
    blind_dep_s := 0.0;
    purge_elapsed_s := 0.0;
    state := 0;
  ELSE
    IF h2p_ok AND h2p_was_ok THEN
      dpdt_h2 := dpdt_h2 + 0.05 * ((ph2_bar - ph2_prev) / 0.02 - dpdt_h2);
    ELSE
      dpdt_h2 := 0.0;
    END_IF;
    IF o2p_ok AND o2p_was_ok THEN
      dpdt_o2 := dpdt_o2 + 0.05 * ((po2_bar - po2_prev) / 0.02 - dpdt_o2);
    ELSE
      dpdt_o2 := 0.0;
    END_IF;
    ph2_prev := ph2_bar;
    po2_prev := po2_bar;
    h2p_was_ok := h2p_ok;
    o2p_was_ok := o2p_ok;
  END_IF;

  (* Derive active setpoints and limits from retained %MW registers *)
  FLT(cfg_min_load_pct, hs_t22);
  hs_t23 := hs_t22;
  IF 10.0 > hs_t23 THEN
    hs_t23 := 10.0;
  END_IF;
  hs_t24 := hs_t23;
  IF 30.0 < hs_t24 THEN
    hs_t24 := 30.0;
  END_IF;
  min_load_pct   := hs_t24;
  FLT(cfg_i_max_a, hs_t25);
  hs_t26 := hs_t25;
  IF 10.0 > hs_t26 THEN
    hs_t26 := 10.0;
  END_IF;
  i_max_a        := hs_t26;
  FLT(cfg_ramp_x100, hs_t27);
  hs_t28 := hs_t27 / 100.0;
  IF 0.1 > hs_t28 THEN
    hs_t28 := 0.1;
  END_IF;
  hs_t29 := hs_t28;
  IF 1.99 < hs_t29 THEN
    hs_t29 := 1.99;
  END_IF;
  max_step_a     := (hs_t29 / 100.0) * i_max_a * 0.02;
  FLT(cfg_cold_t_x10, hs_t30);
  cold_temp_c    := hs_t30 / 10.0;
  FLT(cfg_cold_cap_pct, hs_t31);
  hs_t32 := hs_t31;
  IF 10.0 > hs_t32 THEN
    hs_t32 := 10.0;
  END_IF;
  hs_t33 := hs_t32;
  IF 50.0 < hs_t33 THEN
    hs_t33 := 50.0;
  END_IF;
  cold_cap_a     := (hs_t33 / 100.0) * i_max_a;
  FLT(cfg_cool_on_x10, hs_t34);
  cool_on_c      := hs_t34 / 10.0;
  FLT(cfg_cool_off_x10, hs_t35);
  cool_off_c     := hs_t35 / 10.0;
  FLT(cfg_cool_dwl_x10, hs_t36);
  hs_t37 := hs_t36 / 10.0;
  IF 10.5 > hs_t37 THEN
    hs_t37 := 10.5;
  END_IF;
  cool_min_dwl_s := hs_t37;
  FLT(cfg_overtemp_x10, hs_t38);
  hs_t39 := hs_t38 / 10.0;
  IF 84.0 < hs_t39 THEN
    hs_t39 := 84.0;
  END_IF;
  overtemp_c     := hs_t39;
  FLT(cfg_purge_s, hs_t40);
  hs_t41 := hs_t40;
  IF 1.0 > hs_t41 THEN
    hs_t41 := 1.0;
  END_IF;
  purge_target_s := hs_t41;
  FLT(cfg_p_h2_sp_x100, hs_t42);
  p_h2_sp_bar    := hs_t42 / 100.0;
  FLT(cfg_p_press_x100, hs_t43);
  p_press_bar    := hs_t43 / 100.0;
  FLT(cfg_p_rel_x100, hs_t44);
  p_rel_bar      := hs_t44 / 100.0;
  FLT(cfg_dep_rate_x100, hs_t45);
  hs_t46 := hs_t45 / 100.0;
  IF 0.05 > hs_t46 THEN
    hs_t46 := 0.05;
  END_IF;
  hs_t47 := hs_t46;
  IF 0.45 < hs_t47 THEN
    hs_t47 := 0.45;
  END_IF;
  dep_rate_sp    := hs_t47;
  FLT(cfg_dep_max_x100, hs_t48);
  hs_t49 := hs_t48 / 100.0;
  IF dep_rate_sp > hs_t49 THEN
    hs_t49 := dep_rate_sp;
  END_IF;
  hs_t50 := hs_t49;
  IF 0.48 < hs_t50 THEN
    hs_t50 := 0.48;
  END_IF;
  dep_rate_max   := hs_t50;
  FLT(cfg_lvl_on_x10, hs_t51);
  lvl_on_pct     := hs_t51 / 10.0;
  FLT(cfg_lvl_off_x10, hs_t52);
  lvl_off_pct    := hs_t52 / 10.0;
  FLT(cfg_lvl_ll_x10, hs_t53);
  lvl_ll_pct     := hs_t53 / 10.0;
  FLT(cfg_pump_max_s, hs_t54);
  hs_t55 := hs_t54;
  IF 10.0 > hs_t55 THEN
    hs_t55 := 10.0;
  END_IF;
  hs_t56 := hs_t55;
  IF 58.0 < hs_t56 THEN
    hs_t56 := 58.0;
  END_IF;
  pump_max_s     := hs_t56;
  FLT(cfg_conc_min_x10, hs_t57);
  conc_min_wt    := hs_t57 / 10.0;
  FLT(cfg_conc_max_x10, hs_t58);
  conc_max_wt    := hs_t58 / 10.0;
  FLT(cfg_h2_trip_x10, hs_t59);
  hs_t60 := hs_t59 / 10.0;
  IF 25.0 < hs_t60 THEN
    hs_t60 := 25.0;
  END_IF;
  h2_trip_lel    := hs_t60;
  FLT(cfg_hto_trip_x100, hs_t61);
  hs_t62 := hs_t61 / 100.0;
  IF 1.98 < hs_t62 THEN
    hs_t62 := 1.98;
  END_IF;
  hto_trip_pct   := hs_t62;
  FLT(cfg_blind_dep_s, hs_t63);
  hs_t64 := hs_t63;
  IF 5.0 > hs_t64 THEN
    hs_t64 := 5.0;
  END_IF;
  blind_dep_target_s := hs_t64;

  (* ---- 3. HMI load clamping and command handling ---- *)
  FLT(hmi_load_set, hs_t65);
  hs_t66 := hs_t65;
  IF min_load_pct > hs_t66 THEN
    hs_t66 := min_load_pct;
  END_IF;
  hs_t67 := hs_t66;
  IF 100.0 < hs_t67 THEN
    hs_t67 := 100.0;
  END_IF;
  hs_t68 := hs_t67 + 0.5;
  INT(hs_t68, hs_t69);
  hmi_load_used := hs_t69;

  r_start_clk := di_start_btn;
  r_start(CLK := r_start_clk, Q => r_start_q);
  r_stop_clk := di_stop_btn;
  r_stop(CLK := r_stop_clk, Q => r_stop_q);
  cmd_start := r_start_q;
  cmd_stop  := r_stop_q;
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
  tmr_flow_grace_in := do_circ_pump;
  tmr_flow_grace(IN := tmr_flow_grace_in, PT := 5, TMR_IN := T1, Q => tmr_flow_grace_q, ET => tmr_flow_grace_et, ErrCode => dfb_err);
  tmr_no_flow_in := do_circ_pump AND tmr_flow_grace_q AND (NOT di_flow_ok);
  tmr_no_flow(IN := tmr_no_flow_in, PT := 2, TMR_IN := T2, Q => tmr_no_flow_q, ET => tmr_no_flow_et, ErrCode => dfb_err);
  flow_bad := tmr_no_flow_q;
  tmr_low_low_in := NOT di_low_low_ok;
  tmr_low_low(IN := tmr_low_low_in, PT := 2, TMR_IN := T3, Q => tmr_low_low_q, ET => tmr_low_low_et, ErrCode => dfb_err);
  low_low_bad := tmr_low_low_q;

  (* Concentration outside 28-33 wt% triggers alarm once transmitters are online *)
  conc_alarm := ai_online AND (v_conc >= 0.92) AND (v_conc <= 5.20) AND
                ((conc_wt < conc_min_wt) OR (conc_wt > conc_max_wt));

  IF di_safety_ok THEN
    saw_safety_ok := TRUE;
  END_IF;
  safety_trip := (NOT di_safety_ok) AND (saw_safety_ok OR (state = 1) OR (state = 2) OR (state = 3));

  (* Immediate emergency trips: wire/range fault, safety loop open, H2 LEL, HTO, overtemp, no flow, low-low level *)
  active_fault := wire_fault OR
                  safety_trip OR
                  (ai_online AND ((h2_lel >= h2_trip_lel) OR
                                  (hto_pct >= hto_trip_pct) OR
                                  (temp_c >= overtemp_c) OR
                                  (level_pct <= lvl_ll_pct))) OR
                  flow_bad OR
                  low_low_bad;

  IF active_fault THEN
    IF state <> 5 THEN
      post_fault_dep := TRUE;
      blind_dep_s := 0.0;
    END_IF;
    fault_latched := TRUE;
    state := 5;
    curr_sp_a := 0.0;
    do_rect_en := FALSE;
    do_cool_valve := FALSE;
    do_makeup_pump := FALSE;
    do_n2_purge := FALSE;
    do_circ_pump := FALSE;
  ELSIF cmd_reset AND (state = 5) THEN
    fault_latched := FALSE;
    water_fail := FALSE;
    blind_dep_s := 0.0;
    IF (ph2_bar > 0.10) OR (po2_bar > 0.10) THEN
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
      hs_t70 := pump_off_s + 0.02;
      IF 1000.0 < hs_t70 THEN
        hs_t70 := 1000.0;
      END_IF;
      pump_off_s := hs_t70;
      IF pump_off_s >= 10.5 THEN
        pump_on_s := 0.0;
      END_IF;
      IF (NOT fault_latched) AND (NOT water_fail) AND (pump_off_s >= 10.5) AND (level_pct <= lvl_on_pct) THEN
        pump_cmd := TRUE;
        pump_off_s := 0.0;
        pump_start_lvl := level_pct;
        pump_peak_lvl := level_pct;
      END_IF;
    ELSE
      pump_on_s := pump_on_s + 0.02;
      hs_t71 := pump_peak_lvl;
      IF level_pct > hs_t71 THEN
        hs_t71 := level_pct;
      END_IF;
      pump_peak_lvl := hs_t71;
      (* Hard cap (< 60 s limit; pause < 10 s does not reset stretch) or level reached target *)
      IF (level_pct >= lvl_off_pct) OR (pump_on_s >= pump_max_s) THEN
        pump_cmd := FALSE;
        pump_off_s := 0.0;
      (* If level drops mid-fill or fails to rise after 12 s of pumping, water supply failed *)
      ELSIF (level_pct < pump_peak_lvl - 0.8) OR
            ((pump_on_s >= 12.0) AND (level_pct <= pump_start_lvl + 0.15)) THEN
        pump_cmd := FALSE;
        pump_off_s := 0.0;
        water_fail := TRUE;
        fault_latched := TRUE;
        IF (state = 2) THEN
          state := 3; (* Orderly ramp down *)
        ELSIF (state = 1) THEN
          post_fault_dep := TRUE;
          blind_dep_s := 0.0;
          state := 5;
        END_IF;
      END_IF;
    END_IF;
  ELSE
    pump_cmd := FALSE;
    hs_t72 := pump_off_s + 0.02;
    IF 1000.0 < hs_t72 THEN
      hs_t72 := 1000.0;
    END_IF;
    pump_off_s := hs_t72;
    IF pump_off_s >= 10.5 THEN
      pump_on_s := 0.0;
    END_IF;
  END_IF;
  do_makeup_pump := pump_cmd AND (NOT wire_fault) AND (NOT low_low_bad) AND di_safety_ok;

  (* ---- 6. State Machine ---- *)
  IF state = 1 THEN
    purge_elapsed_s := purge_elapsed_s + 0.02;
  ELSE
    purge_elapsed_s := 0.0;
  END_IF;
  run_dep_ctrl := FALSE;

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

      IF ai_ready AND ((ph2_bar > 0.20) OR (po2_bar > 0.20)) THEN
        state := 4;
      ELSIF cmd_start AND ai_ready AND di_safety_ok AND (NOT fault_latched) AND di_low_low_ok AND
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
      ELSIF purge_elapsed_s >= purge_target_s THEN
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

      (* Current setpoint ramping with cold-stack cap below 50 C *)
      FLT(hmi_load_used, hs_t73);
      load_target_a := (i_max_a / 100.0) * hs_t73;
      IF temp_c < cold_temp_c THEN
        hs_t74 := load_target_a;
        IF cold_cap_a < hs_t74 THEN
          hs_t74 := cold_cap_a;
        END_IF;
        load_target_a := hs_t74;
      END_IF;
      IF curr_sp_a < load_target_a THEN
        hs_t75 := curr_sp_a + max_step_a;
        IF load_target_a < hs_t75 THEN
          hs_t75 := load_target_a;
        END_IF;
        curr_sp_a := hs_t75;
      ELSIF curr_sp_a > load_target_a THEN
        hs_t76 := curr_sp_a - max_step_a;
        IF load_target_a > hs_t76 THEN
          hs_t76 := load_target_a;
        END_IF;
        curr_sp_a := hs_t76;
      END_IF;

      IF cmd_stop THEN
        state := 3;
      END_IF;

    3: (* RAMPDOWN - orderly stop before depressurisation *)
      do_circ_pump := TRUE;
      do_n2_purge := FALSE;
      do_rect_en := TRUE;

      IF curr_sp_a > 0.0 THEN
        hs_t77 := curr_sp_a - max_step_a;
        IF 0.0 > hs_t77 THEN
          hs_t77 := 0.0;
        END_IF;
        curr_sp_a := hs_t77;
      END_IF;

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

      IF (ph2_bar <= 0.10) AND (po2_bar <= 0.10) THEN
        u_h2v_cmd := 0.75;
        u_o2v_cmd := 0.75 * (0.1900 / 0.2516);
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
        run_dep_ctrl := TRUE;
      END_IF;

    5: (* FAULT - latched emergency state *)
      do_rect_en := FALSE;
      do_n2_purge := FALSE;
      do_cool_valve := FALSE;
      do_makeup_pump := FALSE;
      curr_sp_a := 0.0;
      u_out_cmd := 0.0;

      IF post_fault_dep THEN
        hs_t78 := blind_dep_s + 0.02;
        IF 100000.0 < hs_t78 THEN
          hs_t78 := 100000.0;
        END_IF;
        blind_dep_s := hs_t78;
        hs_t79 := blind_dep_target_s * 2.0;
        IF (10.0 / dep_rate_sp) + 60.0 > hs_t79 THEN
          hs_t79 := (10.0 / dep_rate_sp) + 60.0;
        END_IF;
        dep_done := (h2p_ok AND o2p_ok AND (ph2_bar <= 0.10) AND (po2_bar <= 0.10)) OR
                    (h2p_ok AND (NOT o2p_ok) AND (ph2_bar <= 0.05)) OR
                    ((NOT h2p_ok) AND o2p_ok AND (po2_bar <= 0.05)) OR
                    ((NOT h2p_ok) AND (NOT o2p_ok) AND (blind_dep_s >= blind_dep_target_s)) OR
                    (blind_dep_s >= hs_t79);
        IF dep_done THEN
          u_h2v_cmd := 0.0;
          u_o2v_cmd := 0.0;
          do_circ_pump := FALSE;
          post_fault_dep := FALSE;
          blind_dep_s := 0.0;
        ELSIF h2p_ok OR o2p_ok THEN
          run_dep_ctrl := TRUE;
        ELSE
          u_h2v_cmd := 0.75;
          u_o2v_cmd := 0.75 * (0.1900 / 0.2516);
        END_IF;
      ELSE
        u_h2v_cmd := 0.0;
        u_o2v_cmd := 0.0;
        do_circ_pump := FALSE;
      END_IF;
  END_CASE;

  (* Shared RUN / RAMPDOWN pressure & O2-tracking control *)
  IF (state = 2) OR (state = 3) THEN
    IF NOT pressurised THEN
      u_out_cmd := 0.0;
      IF ph2_bar >= p_press_bar THEN
        pressurised := TRUE;
        int_h2p := 0.0;
      END_IF;
    ELSIF (state = 2) OR (ph2_bar > 4.2) THEN
      ff_out := 0.5 * (curr_sp_a / i_max_a);
      err_p := ph2_bar - p_h2_sp_bar;
      u_out_cmd := ff_out + 1.0 * err_p + 0.15 * int_h2p;
      IF ((u_out_cmd > 0.0) AND (u_out_cmd < 1.0)) OR
         ((u_out_cmd <= 0.0) AND (err_p > 0.0)) OR
         ((u_out_cmd >= 1.0) AND (err_p < 0.0)) THEN
        hs_t80 := int_h2p + err_p * 0.02;
        IF -3.0 > hs_t80 THEN
          hs_t80 := -3.0;
        END_IF;
        hs_t81 := hs_t80;
        IF 3.0 < hs_t81 THEN
          hs_t81 := 3.0;
        END_IF;
        int_h2p := hs_t81;
      END_IF;
      hs_t82 := u_out_cmd;
      IF 0.0 > hs_t82 THEN
        hs_t82 := 0.0;
      END_IF;
      hs_t83 := hs_t82;
      IF 1.0 < hs_t83 THEN
        hs_t83 := 1.0;
      END_IF;
      u_out_cmd := hs_t83;
    ELSE
      u_out_cmd := 0.0;
    END_IF;

    IF ph2_bar > p_rel_bar THEN
      hs_t84 := (ph2_bar - p_rel_bar) * 0.8;
      IF 0.0 > hs_t84 THEN
        hs_t84 := 0.0;
      END_IF;
      hs_t85 := hs_t84;
      IF 0.6 < hs_t85 THEN
        hs_t85 := 0.6;
      END_IF;
      u_h2v_cmd := hs_t85;
    ELSE
      u_h2v_cmd := 0.0;
    END_IF;

    hs_t86 := po2_bar;
    IF 0.25 > hs_t86 THEN
      hs_t86 := 0.25;
    END_IF;
    FSQR(hs_t86, hs_t87);
    sqrt_po2 := hs_t87;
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
      hs_t88 := int_o2p + err_dp * 0.02;
      IF -0.5 > hs_t88 THEN
        hs_t88 := -0.5;
      END_IF;
      hs_t89 := hs_t88;
      IF 0.5 < hs_t89 THEN
        hs_t89 := 0.5;
      END_IF;
      int_o2p := hs_t89;
    END_IF;
    hs_t90 := u_o2v_cmd;
    IF 0.0 > hs_t90 THEN
      hs_t90 := 0.0;
    END_IF;
    hs_t91 := hs_t90;
    IF 1.0 < hs_t91 THEN
      hs_t91 := 1.0;
    END_IF;
    u_o2v_cmd := hs_t91;
  END_IF;

  (* Shared closed-loop dP/dt depressurisation control (dual-PT or single-PT fallback, <= 0.5 bar/s, |dp| <= 0.3 bar) *)
  IF run_dep_ctrl THEN
    IF h2p_ok THEN
      dep_cv   := 0.1900;
      dep_p    := ph2_bar;
      dep_rate := -dpdt_h2;
      dep_umax := 1.0;
    ELSE
      dep_cv   := 0.2516;
      dep_p    := po2_bar;
      dep_rate := -dpdt_o2;
      dep_umax := 0.1900 / 0.2516;
    END_IF;

    hs_t92 := dep_p;
    IF 0.25 > hs_t92 THEN
      hs_t92 := 0.25;
    END_IF;
    FSQR(hs_t92, hs_t93);
    sqrt_dep  := hs_t93;
    hs_t94 := dep_rate_max / (dep_cv * sqrt_dep);
    IF dep_umax < hs_t94 THEN
      hs_t94 := dep_umax;
    END_IF;
    u_dep_max := hs_t94;
    rate_err  := dep_rate_sp - dep_rate;

    u_dep_raw := dep_rate_sp / (dep_cv * sqrt_dep) + 0.15 * rate_err + dep_rate_int;
    IF dep_rate > dep_rate_max THEN
      u_dep_raw := u_dep_raw - 1.5 * (dep_rate - dep_rate_max);
    END_IF;
    IF ((u_dep_raw > 0.0) AND (u_dep_raw < u_dep_max)) OR
       ((u_dep_raw <= 0.0) AND (rate_err > 0.0)) OR
       ((u_dep_raw >= u_dep_max) AND (rate_err < 0.0)) THEN
      hs_t95 := dep_rate_int + 0.20 * rate_err * 0.02;
      IF -0.25 > hs_t95 THEN
        hs_t95 := -0.25;
      END_IF;
      hs_t96 := hs_t95;
      IF 0.35 < hs_t96 THEN
        hs_t96 := 0.35;
      END_IF;
      dep_rate_int := hs_t96;
    END_IF;
    hs_t97 := u_dep_raw;
    IF 0.0 > hs_t97 THEN
      hs_t97 := 0.0;
    END_IF;
    hs_t98 := hs_t97;
    IF u_dep_max < hs_t98 THEN
      hs_t98 := u_dep_max;
    END_IF;
    u_dep_cmd := hs_t98;

    IF h2p_ok AND o2p_ok THEN
      u_h2v_cmd := u_dep_cmd;
      hs_t99 := po2_bar;
      IF 0.25 > hs_t99 THEN
        hs_t99 := 0.25;
      END_IF;
      FSQR(hs_t99, hs_t100);
      sqrt_po2  := hs_t100;
      hs_t101 := dep_rate_max / (0.2516 * sqrt_po2);
      IF 1.0 < hs_t101 THEN
        hs_t101 := 1.0;
      END_IF;
      u_o2v_max := hs_t101;
      gain_o2   := 1.0 / (0.2516 * sqrt_po2);
      rate_o2   := -dpdt_o2;
      err_dp    := po2_bar - ph2_bar;
      ff_o2_dep := u_h2v_cmd * (0.1900 * sqrt_dep) / (0.2516 * sqrt_po2);
      u_o2v_raw := ff_o2_dep + (0.60 * gain_o2) * err_dp + (0.15 * gain_o2) * dep_dp_int;
      IF rate_o2 > dep_rate_max THEN
        u_o2v_raw := u_o2v_raw - 1.5 * (rate_o2 - dep_rate_max);
      END_IF;
      IF ((u_o2v_raw > 0.0) AND (u_o2v_raw < u_o2v_max)) OR
         ((u_o2v_raw <= 0.0) AND (err_dp > 0.0)) OR
         ((u_o2v_raw >= u_o2v_max) AND (err_dp < 0.0)) THEN
        hs_t102 := dep_dp_int + err_dp * 0.02;
        IF -0.5 > hs_t102 THEN
          hs_t102 := -0.5;
        END_IF;
        hs_t103 := hs_t102;
        IF 0.5 < hs_t103 THEN
          hs_t103 := 0.5;
        END_IF;
        dep_dp_int := hs_t103;
      END_IF;
      hs_t104 := u_o2v_raw;
      IF 0.0 > hs_t104 THEN
        hs_t104 := 0.0;
      END_IF;
      hs_t105 := hs_t104;
      IF u_o2v_max < hs_t105 THEN
        hs_t105 := u_o2v_max;
      END_IF;
      u_o2v_cmd := hs_t105;
    ELSIF h2p_ok THEN
      u_h2v_cmd  := u_dep_cmd;
      hs_t106 := u_h2v_cmd * (0.1900 / 0.2516);
      IF 1.0 < hs_t106 THEN
        hs_t106 := 1.0;
      END_IF;
      u_o2v_cmd  := hs_t106;
      dep_dp_int := 0.0;
    ELSE
      u_o2v_cmd  := u_dep_cmd;
      hs_t107 := u_o2v_cmd * (0.2516 / 0.1900);
      IF 1.0 < hs_t107 THEN
        hs_t107 := 1.0;
      END_IF;
      u_h2v_cmd  := hs_t107;
      dep_dp_int := 0.0;
    END_IF;
  ELSE
    dep_rate_int := 0.0;
    dep_dp_int := 0.0;
  END_IF;

  (* ---- 7. Cooling solenoid control (64..72 C hysteresis, min 11 s dwell <= 6 ops/min) ---- *)
  hs_t108 := cool_dwell_s + 0.02;
  IF 1000.0 < hs_t108 THEN
    hs_t108 := 1000.0;
  END_IF;
  cool_dwell_s := hs_t108;
  IF (state = 2) OR (state = 3) THEN
    IF NOT di_flow_ok THEN
      IF cool_cmd THEN
        cool_dwell_s := 0.0;
      END_IF;
      cool_cmd := FALSE;
    ELSIF NOT cool_cmd THEN
      IF (temp_c >= cool_on_c) AND (cool_dwell_s >= cool_min_dwl_s) THEN
        cool_cmd := TRUE;
        cool_dwell_s := 0.0;
      END_IF;
    ELSE
      IF (temp_c <= cool_off_c) AND (cool_dwell_s >= cool_min_dwl_s) THEN
        cool_cmd := FALSE;
        cool_dwell_s := 0.0;
      END_IF;
    END_IF;
    do_cool_valve := cool_cmd AND di_flow_ok;
  ELSE
    IF cool_cmd THEN
      cool_dwell_s := 0.0;
    END_IF;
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

  hs_t109 := curr_sp_a / i_max_a;
  IF 0.0 > hs_t109 THEN
    hs_t109 := 0.0;
  END_IF;
  hs_t110 := hs_t109;
  IF 1.0 < hs_t110 THEN
    hs_t110 := 1.0;
  END_IF;
  hs_t111 := hs_t110 * 2000.0 + 0.5;
  INT(hs_t111, hs_t112);
  ao_curr_sp := hs_t112;
  hs_t113 := u_out_act;
  IF 0.0 > hs_t113 THEN
    hs_t113 := 0.0;
  END_IF;
  hs_t114 := hs_t113;
  IF 1.0 < hs_t114 THEN
    hs_t114 := 1.0;
  END_IF;
  hs_t115 := hs_t114 * 2000.0 + 0.5;
  INT(hs_t115, hs_t116);
  ao_h2_out  := hs_t116;
  hs_t117 := u_h2v_act;
  IF 0.0 > hs_t117 THEN
    hs_t117 := 0.0;
  END_IF;
  hs_t118 := hs_t117;
  IF 1.0 < hs_t118 THEN
    hs_t118 := 1.0;
  END_IF;
  hs_t119 := hs_t118 * 32000.0 + 0.5;
  INT(hs_t119, hs_t120);
  ao_h2_vent := hs_t120;
  hs_t121 := u_o2v_act;
  IF 0.0 > hs_t121 THEN
    hs_t121 := 0.0;
  END_IF;
  hs_t122 := hs_t121;
  IF 1.0 < hs_t122 THEN
    hs_t122 := 1.0;
  END_IF;
  hs_t123 := hs_t122 * 32000.0 + 0.5;
  INT(hs_t123, hs_t124);
  ao_o2_vent := hs_t124;
