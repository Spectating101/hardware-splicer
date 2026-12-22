/** Projects kept by the older project workspace: they open at /projects/<id>, with their revisions. */
export function formatProjectName(name) {
  if (!name) return "Untitled project";
  const text = name.replace(/_/g, " ").replace(/\s+/g, " ").trim();
  // Sentence case, so the same name saved two ways reads the same.
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "Untitled project";
}

const savedTime = (project) => {
  const time = Date.parse(project.saved_at || project.created_at || "");
  return Number.isNaN(time) ? -Infinity : time;
};

// Newer first; unknown save times sort last and keep their list order.
const newerFirst = (a, b) => (b > a) - (b < a);

// Same-name projects, ordered by their newest member; each group's newest first.
export function groupProjectsByName(projects) {
  const groups = new Map();
  for (const project of projects) {
    const name = formatProjectName(project.name);
    const key = name.toLowerCase();
    if (!groups.has(key)) groups.set(key, { key, name, members: [] });
    groups.get(key).members.push(project);
  }
  return [...groups.values()].map(({ key, name, members }) => {
    const ordered = members.slice().sort((a, b) => newerFirst(savedTime(a), savedTime(b)));
    return { key, name, latest: ordered[0], older: ordered.slice(1), newest: savedTime(ordered[0]) };
  }).sort((a, b) => newerFirst(a.newest, b.newest));
}

const day = (value) => {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "Not saved";
};

function Row({ project, repeated, onOpen }) {
  const name = formatProjectName(project.name);
  const goal = project.objective && project.objective.toLowerCase() !== name.toLowerCase() ? project.objective : "";
  return (
    <button type="button" data-project-id={project.project_id} onClick={() => onOpen(project.project_id)}>
      <strong>{name}{repeated && <span className="mono"> · {project.project_id.slice(0, 8)}</span>}</strong>
      {goal && <span className="bd-row-goal">{goal}</span>}
      <time>{day(project.saved_at)}</time>
    </button>
  );
}

/** Names repeat (the same idea started twice): the newest is shown, the older copies fold beneath it. */
export function SavedProjects({ projects, onOpen }) {
  if (!projects?.length) return null;
  return (
    <ul className="bd-rows">{groupProjectsByName(projects).map(({ key, name, latest, older }) => (
      <li key={key} data-testid={older.length ? "project-group" : undefined}>
        <Row project={latest} repeated={older.length > 0} onOpen={onOpen} />
        {older.length > 0 && <details><summary>{older.length} more named “{name}”</summary>
          {older.map((project) => <Row key={project.project_id} project={project} repeated onOpen={onOpen} />)}</details>}
      </li>))}</ul>
  );
}
