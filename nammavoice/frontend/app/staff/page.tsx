"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { api, Complaint, errorMessage } from "../lib";

const statuses = ["registered", "assigned", "in_progress", "resolved"];

export default function StaffDashboard() {
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState("");

  async function load() {
    setBusy(true); setError("");
    try {
      setComplaints(await api<Complaint[]>("/staff/complaints"));
    } catch (failure) {
      setError(errorMessage(failure));
    } finally { setBusy(false); }
  }

  useEffect(() => { void load(); }, []);

  async function update(event: FormEvent<HTMLFormElement>, reference: string) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const form = new FormData(event.currentTarget);
    try {
      const updated = await api<Complaint>(`/staff/complaints/${reference}`, {
        method: "PATCH",
        body: JSON.stringify({ status: form.get("status"), assignee: form.get("assignee"), note: form.get("note") }),
      });
      setComplaints((items) => items.map((item) => item.reference === reference ? updated : item));
      setNotice(`${reference} updated. The citizen can now see the new status.`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally { setBusy(false); }
  }

  const visible = complaints.filter((item) =>
    (!filter || item.status === filter) &&
    `${item.reference} ${item.details.street} ${item.details.locality} ${item.details.category}`.toLowerCase().includes(search.toLowerCase()),
  );

  return <main className="shell staff">
    <header className="header"><div className="brand"><span className="brand-mark" aria-hidden="true">ந</span><div><h1>Namma<span>Voice</span></h1><p>Staff workspace</p></div></div><Link href="/">← Citizen app</Link></header>
    <div className="demo-notice"><strong>LOCAL DEMO ONLY.</strong> Not a government system. Department assignments are indicative and require staff verification.</div>
    <section className="intro"><div><p className="eyebrow">OPERATIONS DESK</p><h2>Listen. Assign.<br /><span>Make progress visible.</span></h2><p>Manage local demo complaints with an auditable status history.</p></div></section>
    {error && <div className="error" role="alert">{error}</div>}
    {notice && <div className="success" role="status">{notice}</div>}
    <>
      <div className="metrics">{statuses.map((status) => <div className="card" key={status}><strong>{complaints.filter((item) => item.status === status).length}</strong><span>{status.replaceAll("_", " ")}</span></div>)}</div>
      <section className="card">
        <div className="card-heading"><h3>Complaint queue</h3><div className="actions"><button disabled={busy} onClick={() => void load()}>Refresh</button></div></div>
        <div className="filters"><label>Search reference, street or locality<input value={search} onChange={(event) => setSearch(event.target.value)} /></label><label>Status<select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="">All statuses</option>{statuses.map((status) => <option key={status}>{status}</option>)}</select></label></div>
        {visible.length === 0 && <p>No matching complaints.</p>}
        {visible.map((item) => <article className="complaint-card" key={item.reference}>
          <div className="card-heading"><h3>{item.reference}</h3><span className="status">{item.status_tamil}</span></div>
          <p><strong>{item.details.category}</strong> · {item.details.locality} · {item.details.street}</p>
          <p>Landmark: {item.details.landmark} · Duration: {item.details.duration} · Urgency: <strong>{item.details.urgency}</strong></p>
          <p>Indicative department: {item.department}</p><p className="help">Address is citizen-provided; no street-level geocoding or official ward verification.</p>
          <form className="staff-update" onSubmit={(event) => void update(event, item.reference)}>
            <label>Status<select name="status" defaultValue={item.status} key={`${item.reference}-${item.status}`}>{statuses.map((status) => <option key={status}>{status}</option>)}</select></label>
            <label>Assigned staff<input name="assignee" defaultValue={item.assignee} maxLength={100} /></label>
            <label>Citizen-visible update<input name="note" required minLength={3} maxLength={500} placeholder="Describe the action taken" /></label>
            <button className="primary" disabled={busy}>Save update</button>
          </form>
          <details><summary>Audit history ({item.audit.length})</summary><ul>{item.audit.map((entry, index) => <li key={index}>{new Date(entry.at).toLocaleString()} · {entry.status} · {entry.note}{entry.assignee ? ` · ${entry.assignee}` : ""}</li>)}</ul></details>
        </article>)}
      </section>
    </>
    <footer><Link href="/">← Back to NammaVoice</Link><span>Emergency services: 112 · No official submissions</span></footer>
  </main>;
}
