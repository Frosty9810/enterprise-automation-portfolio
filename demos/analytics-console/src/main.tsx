import { useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { LIMIT, parseReport, type Report } from "./report";
import "./style.css";

const labels = {
  waiting_review: "Waiting for review", complete: "Complete",
  denied: "Denied", needs_operator: "Needs operator",
};
const nodeLabels: Record<string, string> = {
  review: "Record operator decision", event_count: "Count catalog events",
  events_by_day: "Query daily totals", fill_days: "Fill empty days",
};
const errors: Record<string, string> = {
  warehouse_error: "The warehouse query failed.",
  catalog_mismatch: "The warehouse rows disagree with the pinned catalog.",
};

function App() {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const request = useRef(0);

  async function load(file: File | undefined) {
    if (!file) return;
    const sequence = ++request.current;
    setError("");
    setReport(undefined);
    try {
      if (file.size > LIMIT) throw new Error("Choose a report under 64 KB.");
      const loaded = parseReport(await file.text());
      if (sequence === request.current) setReport(loaded);
    } catch (failure) {
      if (sequence === request.current) {
        setError(failure instanceof SyntaxError ? "Choose a valid JSON report." :
          failure instanceof Error ? failure.message : "Could not read this report.");
      }
    }
  }

  function clear() {
    request.current += 1;
    setReport(undefined);
    setError("");
  }

  const maximum = Math.max(1, ...(report?.days.map(day => day.count) ?? []));

  return <main>
    <header className="masthead">
      <p className="eyebrow">FIELDNOTES / ANALYTICS</p>
      <h1>Run Desk</h1>
      <p>Inspect a LangGraph request from its source snapshot to its final result.</p>
    </header>
    <section className="surface intake" aria-label="Import report">
      <div><h2>Open a run export</h2><p>Choose the JSON saved by the analytics CLI.</p></div>
      <label className="picker">Report file<input type="file" accept=".json,application/json"
        onChange={event => { void load(event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} /></label>
      {report && <button type="button" onClick={clear}>Clear report</button>}
    </section>
    {error && <p role="alert" className="alert">{error}</p>}
    {!report && !error && <p className="empty">Import a report to see its review state, data source, and execution trace.</p>}
    {report && <>
      <section className="surface overview" aria-label="Run overview">
        <div><p className="eyebrow">RUN OVERVIEW</p><h2>{report.intent === "daily" ? "Daily catalog" : "Catalog count"}</h2></div>
        <strong role="status" className={`badge ${report.status}`}>{labels[report.status]}</strong>
        <dl><div><dt>Start · inclusive</dt><dd>{report.start}</dd></div>
          <div><dt>End · exclusive</dt><dd>{report.end}</dd></div>
          <div><dt>Catalog events</dt><dd>{report.count ?? "—"}</dd></div></dl>
      </section>
      <div className="details">
        <section className="surface" aria-label="Review and execution">
          <h2>Review & execution</h2>
          {report.pending[0] && <p className="callout">Pending review: {report.pending[0].reason}. Approve or deny using the analytics CLI.</p>}
          {report.decision && <p>Decision: <strong>{report.decision === "approve" ? "Approved" : "Denied"}</strong></p>}
          {report.reason && <p className="alert">{errors[report.reason]}</p>}
          {report.trace.length ? <ol>{report.trace.map((node, index) =>
            <li key={index}>{nodeLabels[node]}</li>)}</ol> : <p>Execution trace is empty.</p>}
        </section>
        <section className="surface" aria-label="Evidence identifiers">
          <h2>Evidence</h2><dl className="identifiers">
            <dt>Thread ID</dt><dd><code>{report.thread_id}</code></dd>
            <dt>Snapshot SHA-256</dt><dd><code>{report.snapshot}</code></dd>
          </dl>
        </section>
      </div>
      {report.days.length > 0 && <section className="surface series">
        <h2>Daily events in the snapshot</h2>
        <table><thead><tr><th scope="col">UTC day</th><th scope="col">Events</th></tr></thead>
          <tbody>{report.days.map(day => <tr key={day.day}><th scope="row">{day.day}</th>
            <td><span aria-hidden="true" className="bar" style={{ width: `${day.count * 75 / maximum}%` }} />{day.count}</td>
          </tr>)}</tbody></table>
      </section>}
    </>}
    <footer>Local report viewer · No credentials or external services required</footer>
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);

