"use client";

import * as React from "react";

type FacilityHit = { title: string; snippet: string; url: string };

type RunResponse = {
  run_id: string;
  recorded_at: string;
  chief_concern_summary: string;
  imaging_review_points: string[];
  patient_education_points: string[];
  facility_hits: FacilityHit[];
  tools_fired: Record<string, boolean>;
  disclaimer: string;
  csv_path: string;
  rolling_context_note: string;
};

const defaultApi = "http://127.0.0.1:8000";

export function ClinicalCaseWorkspace() {
  const [sessionKey, setSessionKey] = React.useState("local-session");
  const [symptoms, setSymptoms] = React.useState("");
  const [scanNotes, setScanNotes] = React.useState("");
  const [file, setFile] = React.useState<File | null>(null);
  const [status, setStatus] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<RunResponse | null>(null);
  const [pending, setPending] = React.useState(false);

  const apiBase = process.env.NEXT_PUBLIC_API_BASE ?? defaultApi;

  async function submit() {
    setPending(true);
    setStatus(null);
    setResult(null);
    const form = new FormData();
    form.append("symptom_text", symptoms);
    form.append("scan_narrative", scanNotes);
    form.append("session_key", sessionKey);
    if (file) {
      form.append("scan_upload", file);
    }
    try {
      const res = await fetch(`${apiBase}/api/v1/clinical-cases/run`, {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const detail = await res.text();
        setStatus(`Request failed (${res.status}): ${detail}`);
        return;
      }
      const payload = (await res.json()) as RunResponse;
      setResult(payload);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Network error");
    } finally {
      setPending(false);
    }
  }

  async function resetSession() {
    setPending(true);
    setStatus(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/clinical-cases/sessions/${encodeURIComponent(sessionKey)}`, {
        method: "DELETE",
      });
      if (!res.ok) {
        setStatus("Reset failed");
        return;
      }
      setResult(null);
      setSymptoms("");
      setScanNotes("");
      setFile(null);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Network error");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="page">
      <h1>Clinical case workspace</h1>
      <p className="lead">
        Text is required. Add an MRI narrative and optional scan upload. The assistant decides when to search for facilities
        and when to append a CSV row.
      </p>

      <div className="notice" role="status">
        <strong>Disclaimer</strong>
        This is not a medical diagnosis. Consult a doctor.
      </div>

      <section className="panel" aria-labelledby="intake-heading">
        <h2 id="intake-heading">Case intake</h2>
        <p className="sub">Session key keeps separate memory per thread.</p>

        <div className="stack">
          <div className="field">
            <label htmlFor="session">Session key</label>
            <input id="session" type="text" value={sessionKey} onChange={(e) => setSessionKey(e.target.value)} />
            <small>Change this to start a separate conversation context.</small>
          </div>
          <div className="field">
            <label htmlFor="symptoms">Symptoms / history</label>
            <textarea id="symptoms" value={symptoms} onChange={(e) => setSymptoms(e.target.value)} />
            <small>
              Required. If you upload a scan without a narrative, mention MRI or scan in this box (backend validation).
            </small>
          </div>
          <div className="field">
            <label htmlFor="scan">MRI or scan narrative</label>
            <textarea id="scan" value={scanNotes} onChange={(e) => setScanNotes(e.target.value)} />
            <small>Optional narrative from the report or your own summary.</small>
          </div>
          <div className="field">
            <label htmlFor="upload">Scan upload</label>
            <input id="upload" type="file" accept="image/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
        </div>

        <div className="actions">
          <button type="button" disabled={pending || !symptoms.trim()} onClick={submit}>
            Run assistant
          </button>
          <button type="button" className="secondary" disabled={pending} onClick={resetSession}>
            Reset session
          </button>
        </div>
      </section>

      {status ? (
        <div className="notice error" role="alert">
          <strong>Something went wrong</strong>
          {status}
        </div>
      ) : null}

      {result ? (
        <section className="panel" aria-labelledby="result-heading">
          <h2 id="result-heading">Structured output</h2>
          <p className="sub">
            Run {result.run_id} — {result.recorded_at}
          </p>

          <div className="result-block">
            <h3>Chief concern summary</h3>
            <p>{result.chief_concern_summary}</p>
          </div>

          <div className="result-block">
            <h3>Imaging review points</h3>
            <ul>
              {result.imaging_review_points.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>

          <div className="result-block">
            <h3>Patient education</h3>
            <ul>
              {result.patient_education_points.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>

          <div className="result-block">
            <h3>Facility search hits</h3>
            {result.facility_hits.length === 0 ? <p>No facility tool results in this run.</p> : null}
            <ul className="hit-list">
              {result.facility_hits.map((hit) => (
                <li key={`${hit.title}-${hit.url}`}>
                  <p>{hit.title}</p>
                  <p>{hit.snippet}</p>
                  {hit.url ? <p className="mono">{hit.url}</p> : null}
                </li>
              ))}
            </ul>
          </div>

          <div className="result-block">
            <h3>Tools fired</h3>
            <p className="mono">{JSON.stringify(result.tools_fired)}</p>
          </div>

          <div className="result-block">
            <h3>CSV path</h3>
            <p className="mono">{result.csv_path}</p>
          </div>

          {result.rolling_context_note ? (
            <div className="result-block">
              <h3>Rolling transcript note</h3>
              <p className="pre">{result.rolling_context_note}</p>
            </div>
          ) : null}

          <div className="notice" role="status">
            <strong>Reminder</strong>
            {result.disclaimer}
          </div>
        </section>
      ) : null}
    </main>
  );
}
