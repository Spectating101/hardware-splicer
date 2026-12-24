/** How the workbench files HS's tools, and inputs that run against files tracked in this repository. */

export const TOOL_GROUPS = [
  ["Board", ["hs_component_board", "hs_plan_circuit", "hs_review_kicad_schematic", "hs_krt_route", "hs_route_copper", "hs_trace_current",
    "hs_check_board_parts", "hs_import_eagle_module", "hs_repair_scenario", "hs_prism_route_metrics", "hs_kicad_live_edit",
    "hs_firmware_c3_check", "hs_harness_check", "hs_lint_board_design", "hs_check_design_brief", "hs_fet_switching_loss",
    "hs_firmware_compile", "hs_firmware_sim", "hs_circuit_acceptance", "hs_buildability_gate"]],
  ["Sizing", ["hs_device_review", "hs_battery_runtime", "hs_energy_budget", "hs_prop_hover", "hs_check_propulsion",
    "hs_pick_propulsion", "hs_size_arm_actuators", "hs_size_rover_drive", "hs_rocker_bogie", "hs_linear_axis",
    "hs_delay_chain", "hs_part_signal", "hs_shared_supply", "hs_projected_light", "hs_tip_over", "hs_web_part_check", "hs_screw_drive", "hs_steel_section"]],
  ["Mechanical", ["hs_step_fit", "hs_travel_check", "hs_adapter_bracket", "hs_fem_screen", "hs_fem_link_check", "hs_printed_part_check", "hs_fem_build_cases", "hs_print_check", "hs_mesh_to_cad", "hs_arm_kinematics", "hs_motion_sweep", "hs_rover_chassis", "hs_clamshell_hinge", "hs_clamshell_case", "hs_fold_case", "hs_fold_deck", "hs_form_check", "hs_model_search", "hs_part_model", "hs_machine_model", "hs_assembly_quality"]],
  ["Salvage and parts", ["hs_junk_lookup", "hs_splice_map", "hs_what_can_i_build", "hs_salvage_resources", "hs_identify_part",
    "hs_price_parts", "hs_bom_check", "hs_route_economics", "hs_bom_pricing_audit", "hs_assess_substitution"]],
  ["Research", ["hs_prior_art_search", "hs_capability_search", "hs_read_board", "hs_external_tools", "hs_atlas_intake"]],
  ["Engine", ["hs_clarify_hardware_intent", "hs_suggest_modules", "hs_modules_catalog", "hs_resolve_parts", "hs_compose",
    "hs_compose_drc_agent", "hs_compose_bench_loop", "hs_plan_circuit_synthesis", "hs_synthesize_circuit", "hs_design_quality",
    "hs_inspect_fab", "hs_render_project_package", "hs_list_catalog_builds", "hs_verify_engine", "hs_sdk_info", "hs_engine_doctor", "hs_prompt_to_job",
    "hs_read_request"]],
  ["Salvage splice", ["hs_plan_salvage", "hs_salvage_bringup", "hs_splice_build", "hs_splice_golden_loop",
    "hs_splice_bench_status", "hs_splice_bench_capture_template", "hs_splice_bench_submit", "hs_splice_bench_submit_capture",
    "hs_vision_capabilities", "hs_salvage_fit", "hs_salvage_spec_check"]],
  ["Projects", ["hs_project_open", "hs_project_status", "hs_project_record", "hs_measurements_needed", "hs_record_readings", "hs_project_write_artifact",
    "hs_project_link_design", "hs_device_lab", "hs_record_outcome"]],
];

const GROUP_OF = new Map(TOOL_GROUPS.flatMap(([group, names]) => names.map((n) => [n, group])));
export const groupOf = (name) => GROUP_OF.get(name) ?? "Other";

export const ROLE_LABELS = {
  routing: "Routing", checking: "Checking", cad: "CAD", interface: "Interface", fab: "Fabrication",
  data: "Data", direction: "Direction", simulation: "Simulation", repair: "Repair", firmware: "Firmware",
};

/** Readable name: hs_size_rover_drive -> "Size rover drive". The tool id stays visible beside it. */
export function toolTitle(name) {
  const words = name.replace(/^hs_/, "").split("_");
  const text = words.join(" ")
    .replace(/\bkicad\b/g, "KiCad").replace(/\bbom\b/g, "BOM").replace(/\bstep\b/g, "STEP")
    .replace(/\bfem\b/g, "FEM").replace(/\b(krt|fet|mcp|pcb|usb|cad|stl|ic)\b/g, (w) => w.toUpperCase()).replace(/\bc3\b/g, "for ESP32-C3").replace(/\beagle\b/g, "Eagle");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const BUS_A = "projects/hs-bus-a/kicad/hs_bus_a";

export const EXAMPLES = {
  hs_review_kicad_schematic: { schematic: `${BUS_A}.kicad_sch` },
  hs_trace_current: { pcb: `${BUS_A}.kicad_pcb`, net_currents_a: { "/VIN_12V": 5, "/DXL_VDD1": 2.5, "/DXL_VDD2": 2.5, "/DXL_VDD3": 2.5 } },
  hs_step_fit: { step: "tests/fixtures/step_fit/overlap_demo.step", density_g_cm3: { "*": 1.24 } },
  // HS-ARM-A's gripper jaw at stall: held where the horn and idler grip it, pushed by the object at the fingertip.
  hs_fem_link_check: {
    step: "projects/hs-arm-a/print/gripper_jaw.step",
    axis_mm: [330.95, 0, 111.95],
    clamp_at: [[332.86, -21, 111.95], [332.86, 23.4, 111.95]],
    clamp_radius_mm: 9.75,
    load_at: [[379.95, 0, 91.95]],
    force_n: [0, 0, 30.64],
  },
  // Every printed part of the cheaper arm, as its build describes them: held where the driving horn grips, loaded by
  // the next servo's stall torque. Each case runs three meshes; the panel shows each one as it finishes.
  hs_fem_build_cases: { cases: "projects/hs-arm-a/rev-b/fea/load_cases.json", parts: ["gripper_jaw", "upper_arm"] },
  // Will the cheaper arm's jaw hold as it will actually print? Held on its horn and idler, the gripper servo's stall on
  // its contact face; checked solid, sliced six ways, then as printed under Prusa's default and SO-101's denser profile.
  hs_printed_part_check: {
    step: "projects/hs-arm-a/rev-b/print/gripper_jaw.step", stl: "projects/hs-arm-a/rev-b/print/gripper_jaw.stl",
    axis_mm: [325.5, 0.0, 107.9], moment_axis: [0, 1, 0], force_n: [0.0, 0.0, 60.041],
    clamp_at: [[333.0, 18.7, 107.9], [333.0, -17.7, 107.9]], clamp_radius_mm: 10.0,
    clamp_centre_mm: [325.5, 0.0, 107.9], clamp_axis: [0, 1, 0], load_at: [[374.5, 0.0, 87.9]],
    profiles: ["default", "so101"],
  },
  // Slice the cheaper arm's jaw six ways and pick the way up that holds with least support, from the stall record.
  hs_print_check: { stl: "projects/hs-arm-a/rev-b/print", parts: ["gripper_jaw"], strength: "projects/hs-arm-a/fea/build_stall_cases.json", revision: "B" },
  hs_splice_map: { ask: "Android phone without battery and cameras: does it run?" },
  hs_junk_lookup: { needs: ["drive_motors", "camera", "wifi_compute", "battery_pack"] },
  hs_what_can_i_build: { have: ["esp32-devkitc-v4", "adafruit-bh1750-stemma-qt"] },
  hs_identify_part: { marking: "AMS1117" },
  hs_size_arm_actuators: { links_mm: [150, 150], payload_kg: 0.2, supply_v: 12, max_stall_share: 0.5 },
  hs_size_rover_drive: { mass_kg: 1.2, wheel_mm: 80, speed_m_s: 0.4, slope_deg: 10 },
  hs_device_review: { example: "esp32_oled_bme280_usb" },
  hs_battery_runtime: { capacity_mah: 2600, period_s: 600, sleep_ua: 10, phases: [{ label: "LoRa transmit", ma: 120, seconds: 0.5 }] },
  hs_capability_search: { query: "fem screening" },
  hs_prior_art_search: { query: "smartphone robot rover", sources: ["hs_own"], limit: 20 },
  hs_external_tools: {},
  hs_list_catalog_builds: {},
  hs_modules_catalog: {},
  hs_suggest_modules: { goal: "temperature logger with an OLED display" },
  hs_plan_salvage: { goal: "rover from an old phone and a toy car", parts: [{ name: "Old Android phone", type: "phone" },
    { name: "RC toy car", type: "rc_car" }] },
  // Per-net copper length, vias and differential-pair skew on the USB bridge board (needs prism-kicad). Its FT232R
  // runs USB full speed, which has no sourced intra-pair length limit; only the USB pair is classed.
  hs_prism_route_metrics: { project: "projects/hs-bus-a/kicad/hs_bus_a.kicad_pro", pair_classes: { "USB*": "usb_full_speed" } },
};

export const OUTCOME_LABEL = {
  clean: "clean", failed: "failed", recorded: "recorded", not_run: "not run", unknown: "not recorded",
};
