import DigitalStudyLibrary from "./DigitalStudyLibrary.jsx";

/** Registered designs a person can open, change one requirement of, and run again. A new idea starts on the start page. */
export default function ReferenceDesigns({ online, busy, onStart }) {
  return (
    <div className="new-project" data-testid="reference-designs">
      <header className="projects-heading"><div><h1>Reference designs</h1>
        <p className="muted">Open one, change what it must do, and HS works it out and checks it again.</p></div></header>
      <DigitalStudyLibrary online={online} busy={busy} onStart={onStart} />
    </div>
  );
}
