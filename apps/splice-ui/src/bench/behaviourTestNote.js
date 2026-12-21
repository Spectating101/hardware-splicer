const MACHINES = {
  heated_mass: "heating and holding a temperature",
  liquid_tank: "keeping a tank's level",
  geared_actuator: "driving a stroke between its end stops",
  energy_battery: "cutting and reconnecting a battery's load",
};

/** What a pass on this job will and will not mean, said before anyone runs it. */
export function behaviourTestNote(scaffold) {
  const checks = scaffold?.function_checks;
  const unread = scaffold?.request_reading && !scaffold.request_reading.ran;
  if (checks?.class) {
    const open = checks.not_checked?.length || 0;
    return `HS will run the design's firmware on ${MACHINES[checks.class] || checks.class}.`
      + (open ? ` ${open} thing${open === 1 ? "" : "s"} the request asks for ${open === 1 ? "has" : "have"} no test and need${open === 1 ? "s" : ""} a person: see brief.md.` : "");
  }
  const why = unread
    ? `the request could not be read (${scaffold.request_reading.why || "no reason given"})`
    : checks ? "HS has no test for this kind of machine" : "no model read the request";
  return `No behaviour test: ${why}. A pass will only mean the parts, files and fit check out, not that the machine does its job.`;
}
