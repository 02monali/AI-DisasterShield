import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { AlertTriangle, BedDouble, History, Navigation, Plus, ShieldCheck, SlidersHorizontal, Users, X } from "lucide-react";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { toast } from "sonner";
import { apiRequest, messageFromError } from "../lib/api";

const STATUS_LABELS = { available: "Spaces available", limited: "Limited spaces", full: "Full" };
const CHANGE_LABELS = { baseline: "Starting record", registered: "Registered", capacity_update: "Capacity update", occupancy_update: "Occupancy update", current: "Current record" };
const POLICY_OPTIONS = {
  rescue_update_scope: { label: "Rescue occupancy updates", options: [["assigned", "Only shelters assigned to their team"], ["any", "Any rescue member, any shelter"]] },
  registration: { label: "Who can register shelters", options: [["administrator", "Administrators only"], ["administrator_and_rescue", "Administrators and rescue teams"]] },
  alert_mode: { label: "Dashboard alert banner", options: [["full_and_near", "Full, and nearly full (90%+)"], ["full_only", "Only when a shelter is full"]] },
};

function figures(shelter) {
  const capacity = Number(shelter.capacity) || 0;
  const occupied = Math.min(Math.max(Number(shelter.occupied ?? capacity - (Number(shelter.available_spaces) || 0)) || 0, 0), capacity);
  const available = capacity - occupied;
  const percent = capacity ? Math.round((occupied / capacity) * 100) : 100;
  const status = shelter.availability_status || (available === 0 ? "full" : available / (capacity || 1) < 0.2 ? "limited" : "available");
  return { capacity, occupied, available, percent, status };
}

const formatTime = (value) => (value ? new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");

function sourceLabel(shelter) {
  if (shelter.is_demo) {
    if (shelter.capacity_source === "administrator_update" || shelter.capacity_source === "rescue_update") return `DEMO SHELTER • FIGURES UPDATED ${formatTime(shelter.updated_at)}`;
    return "DEMO DATA • NOT LIVE CAPACITY";
  }
  const by = shelter.capacity_source === "rescue_update" ? "RESCUE TEAM" : shelter.capacity_source === "registration" ? "REGISTRATION" : "COMMAND CENTRE";
  return `REGISTERED SHELTER • ${by} • ${formatTime(shelter.updated_at)}`;
}

/** Loads /api/shelters (shelters, totals, alerts, policy, permissions) for the signed-in member. */
export function useShelterData() {
  const { getToken } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const reload = useCallback(async () => {
    try {
      const { data: result } = await apiRequest(getToken, "get", "/shelters");
      setData(result);
      setError(null);
      return result;
    } catch (requestError) {
      setError(messageFromError(requestError));
      return null;
    }
  }, [getToken]);
  useEffect(() => { reload(); }, [reload]);
  return { data, error, reload };
}

export function ShelterAlertBanner({ alerts, testId = "shelter-alert-banner", onReview }) {
  if (!alerts?.length) return null;
  const full = alerts.filter((alert) => alert.level === "full");
  const near = alerts.filter((alert) => alert.level === "near_full");
  const critical = full.length > 0;
  return (
    <section className={`shelter-alert-banner ${critical ? "critical" : "warning"}`} role="alert" data-testid={testId}>
      <AlertTriangle />
      <div>
        <strong data-testid={`${testId}-title`}>{critical ? `${full.length} shelter${full.length > 1 ? "s" : ""} at full capacity` : `${near.length} shelter${near.length > 1 ? "s" : ""} nearly full`}{critical && near.length ? ` • ${near.length} nearly full` : ""}</strong>
        <ul>
          {alerts.slice(0, 4).map((alert) => (
            <li key={alert.shelter_id} data-testid={`${testId}-item-${alert.shelter_id}`}>
              <b className={alert.level}>{alert.level === "full" ? "FULL" : `${alert.occupancy_percent}%`}</b> {alert.name} — {alert.available_spaces} of {alert.capacity} spaces left{alert.is_demo ? " (demo record)" : ""}
            </li>
          ))}
          {alerts.length > 4 && <li>+{alerts.length - 4} more</li>}
        </ul>
      </div>
      {onReview && <button type="button" className="secondary-button" onClick={onReview} data-testid={`${testId}-review`}>Review shelters</button>}
    </section>
  );
}

export function ShelterTotals({ shelters, testId = "shelter-totals" }) {
  const totals = shelters.reduce((sum, shelter) => {
    const f = figures(shelter);
    return { capacity: sum.capacity + f.capacity, occupied: sum.occupied + f.occupied, available: sum.available + f.available, full: sum.full + (f.status === "full" ? 1 : 0) };
  }, { capacity: 0, occupied: 0, available: 0, full: 0 });
  return (
    <div className="shelter-totals" data-testid={testId}>
      <div><span>Shelters</span><b data-testid={`${testId}-count`}>{shelters.length}</b></div>
      <div><span>Total capacity</span><b data-testid={`${testId}-capacity`}>{totals.capacity}</b></div>
      <div><span>Occupied</span><b data-testid={`${testId}-occupied`}>{totals.occupied}</b></div>
      <div className="available"><span>Available</span><b data-testid={`${testId}-available`}>{totals.available}</b></div>
      <div className={totals.full ? "full" : ""}><span>At capacity</span><b data-testid={`${testId}-full`}>{totals.full}</b></div>
    </div>
  );
}

const isWhole = (value) => value !== "" && Number.isInteger(Number(value));

function CapacityEditor({ shelter, index, prefix, onSave, busy }) {
  const [capacity, setCapacity] = useState(String(shelter.capacity));
  const [occupied, setOccupied] = useState(String(shelter.occupied));
  useEffect(() => { setCapacity(String(shelter.capacity)); setOccupied(String(shelter.occupied)); }, [shelter.capacity, shelter.occupied]);
  const cap = Number(capacity); const occ = Number(occupied);
  const invalid = !isWhole(capacity) || !isWhole(occupied) || cap < 1 || occ < 0 || occ > cap;
  const unchanged = cap === shelter.capacity && occ === shelter.occupied;
  const submit = (event) => { event.preventDefault(); if (!invalid && !unchanged) onSave(shelter.id, { capacity: cap, occupied: occ }); };
  return (
    <form className="shelter-editor" onSubmit={submit} data-testid={`${prefix}-shelter-editor-${index}`}>
      <label>Total capacity<input type="number" min="1" step="1" required value={capacity} disabled={busy} onChange={(e) => setCapacity(e.target.value)} data-testid={`${prefix}-shelter-capacity-input-${index}`} /></label>
      <label>Occupied<input type="number" min="0" step="1" required value={occupied} disabled={busy} onChange={(e) => setOccupied(e.target.value)} data-testid={`${prefix}-shelter-occupied-input-${index}`} /></label>
      <button className="primary-button compact" disabled={busy || invalid || unchanged} data-testid={`${prefix}-shelter-save-${index}`}>{busy ? <><span className="loader small" /> Saving…</> : "Save"}</button>
      {invalid && capacity !== "" && occupied !== "" && <small className="shelter-editor-error" data-testid={`${prefix}-shelter-editor-error-${index}`}>Use whole numbers; occupied cannot exceed capacity.</small>}
    </form>
  );
}

function OccupancyEditor({ shelter, index, prefix, onSave, busy }) {
  const [occupied, setOccupied] = useState(String(shelter.occupied));
  useEffect(() => { setOccupied(String(shelter.occupied)); }, [shelter.occupied]);
  const occ = Number(occupied);
  const invalid = !isWhole(occupied) || occ < 0 || occ > shelter.capacity;
  const unchanged = occ === shelter.occupied;
  const submit = (event) => { event.preventDefault(); if (!invalid && !unchanged) onSave(shelter.id, { occupied: occ }); };
  return (
    <form className="shelter-editor occupancy" onSubmit={submit} data-testid={`${prefix}-shelter-occupancy-editor-${index}`}>
      <label>Occupied now (max {shelter.capacity})<input type="number" min="0" max={shelter.capacity} step="1" required value={occupied} disabled={busy} onChange={(e) => setOccupied(e.target.value)} data-testid={`${prefix}-shelter-occupancy-input-${index}`} /></label>
      <button className="primary-button compact" disabled={busy || invalid || unchanged} data-testid={`${prefix}-shelter-occupancy-save-${index}`}>{busy ? <><span className="loader small" /> Saving…</> : "Update occupancy"}</button>
      {invalid && occupied !== "" && <small className="shelter-editor-error" data-testid={`${prefix}-shelter-occupancy-error-${index}`}>Enter a whole number from 0 to {shelter.capacity}.</small>}
    </form>
  );
}

export function ShelterHistoryChart({ shelterId, refreshKey, testId }) {
  const { getToken } = useAuth();
  const [history, setHistory] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let cancelled = false;
    setError(null);
    apiRequest(getToken, "get", `/shelters/${shelterId}/history`, undefined, { params: { limit: 100 } })
      .then(({ data }) => { if (!cancelled) setHistory(data); })
      .catch((requestError) => { if (!cancelled) setError(messageFromError(requestError)); });
    return () => { cancelled = true; };
  }, [getToken, shelterId, refreshKey]);
  if (error) return <div className="shelter-history error" data-testid={`${testId}-error`}>{error}</div>;
  if (!history) return <div className="shelter-history" data-testid={`${testId}-loading`}><span className="loader small" /> Loading history…</div>;
  const minuteLabel = (value) => new Date(value).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const minuteLabels = history.entries.map((entry) => minuteLabel(entry.recorded_at));
  const needSeconds = new Set(minuteLabels).size !== minuteLabels.length;
  const points = history.entries.map((entry, index) => ({ ...entry, label: needSeconds ? new Date(entry.recorded_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : minuteLabels[index] }));
  return (
    <div className="shelter-history" data-testid={testId}>
      <div className="shelter-history-head"><span>OCCUPANCY HISTORY • {points.length} RECORD{points.length === 1 ? "" : "S"}</span>{history.is_demo && <small>DEMO SHELTER</small>}</div>
      {points.length < 2 && <p className="shelter-history-note" data-testid={`${testId}-single`}>Only one record so far. Changes made from now on will build this chart.</p>}
      <div className="shelter-history-chart">
        <ResponsiveContainer width="100%" height={180}>
          <ComposedChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: -18 }}>
            <CartesianGrid stroke="rgba(56,189,248,.12)" vertical={false} />
            <XAxis dataKey="label" tick={{ fill: "#7d8da3", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "rgba(56,189,248,.2)" }} minTickGap={24} />
            <YAxis allowDecimals={false} tick={{ fill: "#7d8da3", fontSize: 10 }} tickLine={false} axisLine={false} />
            <Tooltip contentStyle={{ background: "#0e1726", border: "1px solid rgba(56,189,248,.3)", color: "#f8fafc", fontSize: 12 }} labelStyle={{ color: "#8fa1b7" }} formatter={(value, name) => [value, name === "occupied" ? "Occupied" : "Capacity"]} labelFormatter={(label, payload) => `${label} • ${CHANGE_LABELS[payload?.[0]?.payload?.change_type] || "Update"}`} />
            <Area type="stepAfter" dataKey="occupied" stroke="#00f0ff" fill="rgba(0,240,255,.15)" strokeWidth={2} isAnimationActive={false} />
            <Line type="stepAfter" dataKey="capacity" stroke="#f59e0b" strokeDasharray="5 4" dot={false} strokeWidth={1.5} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="shelter-history-legend"><span><i className="occ" /> Occupied</span><span><i className="cap" /> Capacity</span></div>
    </div>
  );
}

function ShelterCard({ shelter, index, prefix, permissions, teams, busyIds, onSaveCapacity, onSaveOccupancy, onAssign, onVerify, refreshKey }) {
  const [showHistory, setShowHistory] = useState(false);
  const f = figures(shelter);
  const team = teams.find((item) => item.id === shelter.assigned_team_id);
  const busy = busyIds.has(shelter.id);
  return (
    <article className={`status-${f.status}`} data-testid={`${prefix}-shelter-${index}`}>
      <ShieldCheck />
      <div>
        <span className={shelter.is_demo ? "demo-card-label" : "demo-card-label updated"} data-testid={`${prefix}-shelter-source-${index}`}>{sourceLabel(shelter)}</span>
        <h3 data-testid={`${prefix}-shelter-name-${index}`}>{shelter.name}</h3>
        {!shelter.is_demo && !shelter.verified && (
          <div className="unverified-row" data-testid={`${prefix}-shelter-unverified-${index}`}>
            <span className="unverified-badge">UNVERIFIED • FIELD REGISTERED</span>
            {permissions.can_manage_capacity && <button type="button" className="secondary-button compact" disabled={busy} onClick={() => onVerify(shelter.id)} data-testid={`${prefix}-shelter-verify-${index}`}>Verify</button>}
          </div>
        )}
        <p>{shelter.address}{shelter.contact ? ` • ${shelter.contact}` : ""}</p>
        <div className="capacity-head"><strong className={`availability ${f.status}`} data-testid={`${prefix}-shelter-status-${index}`}>{STATUS_LABELS[f.status]}</strong><small>{f.percent}% occupied</small></div>
        <div className="capacity-bar" role="progressbar" aria-label={`${shelter.name} occupancy`} aria-valuemin={0} aria-valuemax={f.capacity} aria-valuenow={f.occupied}><i style={{ width: `${f.percent}%` }} /></div>
        <dl className="capacity-figures">
          <div><dt><BedDouble size={12} /> Capacity</dt><dd data-testid={`${prefix}-shelter-capacity-${index}`}>{f.capacity}</dd></div>
          <div><dt><Users size={12} /> Occupied</dt><dd data-testid={`${prefix}-shelter-occupied-${index}`}>{f.occupied}</dd></div>
          <div><dt>Available</dt><dd className="available" data-testid={`${prefix}-shelter-available-${index}`}>{f.available}</dd></div>
        </dl>
        {(permissions.can_assign_team || teams.length > 0) && (
          <div className="shelter-team-row">
            <span>Assigned team</span>
            {permissions.can_assign_team
              ? <select aria-label={`Assign rescue team for ${shelter.name}`} value={shelter.assigned_team_id || ""} disabled={busy} onChange={(e) => onAssign(shelter.id, e.target.value || null)} data-testid={`${prefix}-shelter-team-select-${index}`}><option value="">Unassigned</option>{teams.map((item) => <option key={item.id} value={item.id}>{item.name}{item.data_origin === "sample" ? " (DEMO)" : ""}</option>)}</select>
              : <b data-testid={`${prefix}-shelter-team-${index}`}>{team ? team.name : "Unassigned"}</b>}
          </div>
        )}
        {permissions.can_manage_capacity
          ? <CapacityEditor shelter={{ ...shelter, capacity: f.capacity, occupied: f.occupied }} index={index} prefix={prefix} onSave={onSaveCapacity} busy={busy} />
          : shelter.can_update_occupancy && onSaveOccupancy && <OccupancyEditor shelter={{ ...shelter, capacity: f.capacity, occupied: f.occupied }} index={index} prefix={prefix} onSave={onSaveOccupancy} busy={busy} />}
        <button type="button" className="history-toggle" onClick={() => setShowHistory((value) => !value)} aria-expanded={showHistory} data-testid={`${prefix}-shelter-history-toggle-${index}`}><History size={13} /> {showHistory ? "Hide capacity history" : "Show capacity history"}</button>
        {showHistory && <ShelterHistoryChart shelterId={shelter.id} refreshKey={refreshKey} testId={`${prefix}-shelter-history-${index}`} />}
      </div>
      <button type="button" className="map-link" data-testid={`${prefix}-shelter-directions-${index}`} onClick={() => window.open(`https://www.openstreetmap.org/?mlat=${shelter.latitude}&mlon=${shelter.longitude}#map=16/${shelter.latitude}/${shelter.longitude}`, "_blank", "noopener,noreferrer")} aria-label={`View ${shelter.name} on map`} title="View on map"><Navigation size={16} /></button>
    </article>
  );
}

const emptyShelter = { name: "", address: "", latitude: "", longitude: "", capacity: "", occupied: "0", contact: "", assigned_team_id: "" };

function ShelterRegisterForm({ prefix, teams, canChooseTeam, memberTeamId, onRegistered, onCancel }) {
  const { getToken } = useAuth();
  const [form, setForm] = useState(emptyShelter);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState(null);
  const set = (key) => (event) => { setProblem(null); setForm((current) => ({ ...current, [key]: event.target.value })); };
  const useMyLocation = () => {
    if (!navigator.geolocation) { toast.error("Location is not available in this browser."); return; }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => setForm((current) => ({ ...current, latitude: coords.latitude.toFixed(5), longitude: coords.longitude.toFixed(5) })),
      () => toast.error("Location permission was denied. Enter coordinates manually."),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };
  const validate = () => {
    if (form.name.trim().length < 3) return "Shelter name must have at least 3 characters.";
    if (form.address.trim().length < 5) return "Address must have at least 5 characters.";
    const lat = Number(form.latitude); const lng = Number(form.longitude);
    if (form.latitude === "" || Number.isNaN(lat) || lat < -90 || lat > 90) return "Latitude must be between -90 and 90.";
    if (form.longitude === "" || Number.isNaN(lng) || lng < -180 || lng > 180) return "Longitude must be between -180 and 180.";
    if (!isWhole(form.capacity) || Number(form.capacity) < 1) return "Capacity must be a whole number of at least 1.";
    if (!isWhole(form.occupied) || Number(form.occupied) < 0) return "Occupied must be a whole number of 0 or more.";
    if (Number(form.occupied) > Number(form.capacity)) return "Occupied cannot exceed capacity.";
    return null;
  };
  const submit = async (event) => {
    event.preventDefault();
    const issue = validate();
    setProblem(issue);
    if (issue) return;
    setSaving(true);
    try {
      const payload = { name: form.name.trim(), address: form.address.trim(), latitude: Number(form.latitude), longitude: Number(form.longitude), capacity: Number(form.capacity), occupied: Number(form.occupied), contact: form.contact.trim() || null, assigned_team_id: canChooseTeam ? form.assigned_team_id || null : null };
      const { data } = await apiRequest(getToken, "post", "/shelters", payload);
      toast.success(`${data.name} registered (${data.id}).`);
      setForm(emptyShelter);
      onRegistered(data);
    } catch (requestError) {
      const message = messageFromError(requestError);
      setProblem(message);
      toast.error(message);
    } finally {
      setSaving(false);
    }
  };
  const ownTeam = teams.find((item) => item.id === memberTeamId);
  return (
    <form className="shelter-register-form" onSubmit={submit} noValidate data-testid={`${prefix}-shelter-register-form`}>
      <div className="shelter-register-head"><div><span className="eyebrow">NEW REGISTERED SHELTER</span><h3>Register a shelter</h3><p>Enter verified details only. Registered shelters are shown as real records, separate from demo data.</p></div><button type="button" className="icon-close" onClick={onCancel} aria-label="Close registration form" data-testid={`${prefix}-shelter-register-cancel`}><X size={16} /></button></div>
      <label className="wide">Shelter name<input value={form.name} onChange={set("name")} maxLength={120} required data-testid={`${prefix}-register-name-input`} /></label>
      <label className="wide">Address<input value={form.address} onChange={set("address")} maxLength={200} required data-testid={`${prefix}-register-address-input`} /></label>
      <label>Latitude<input type="number" step="any" value={form.latitude} onChange={set("latitude")} required data-testid={`${prefix}-register-latitude-input`} /></label>
      <label>Longitude<input type="number" step="any" value={form.longitude} onChange={set("longitude")} required data-testid={`${prefix}-register-longitude-input`} /></label>
      <button type="button" className="secondary-button compact location-button" onClick={useMyLocation} data-testid={`${prefix}-register-use-location`}><Navigation size={14} /> Use my location</button>
      <label>Total capacity<input type="number" min="1" step="1" value={form.capacity} onChange={set("capacity")} required data-testid={`${prefix}-register-capacity-input`} /></label>
      <label>Currently occupied<input type="number" min="0" step="1" value={form.occupied} onChange={set("occupied")} required data-testid={`${prefix}-register-occupied-input`} /></label>
      <label className="wide">Contact (optional)<input value={form.contact} onChange={set("contact")} maxLength={120} data-testid={`${prefix}-register-contact-input`} /></label>
      {canChooseTeam
        ? <label className="wide">Assigned rescue team<select value={form.assigned_team_id} onChange={set("assigned_team_id")} data-testid={`${prefix}-register-team-select`}><option value="">Unassigned</option>{teams.map((item) => <option key={item.id} value={item.id}>{item.name}{item.data_origin === "sample" ? " (DEMO)" : ""}</option>)}</select></label>
        : <p className="wide register-team-note" data-testid={`${prefix}-register-team-note`}>This shelter will be assigned to {ownTeam ? ownTeam.name : "your rescue team"}.</p>}
      {problem && <p className="wide shelter-editor-error" role="alert" data-testid={`${prefix}-register-error`}>{problem}</p>}
      <button className="primary-button wide" disabled={saving} data-testid={`${prefix}-register-submit`}>{saving ? <><span className="loader small" /> Registering…</> : "Register shelter"}</button>
    </form>
  );
}

function ShelterPolicyPanel({ policy, onSaved }) {
  const { getToken } = useAuth();
  const [draft, setDraft] = useState(policy);
  const [saving, setSaving] = useState(false);
  useEffect(() => { setDraft(policy); }, [policy]);
  const changed = Object.keys(POLICY_OPTIONS).some((key) => draft[key] !== policy[key]);
  const save = async () => {
    setSaving(true);
    try { await apiRequest(getToken, "put", "/shelters/policy", draft); toast.success("Shelter settings saved."); await onSaved(); } catch (requestError) { toast.error(messageFromError(requestError)); } finally { setSaving(false); }
  };
  return (
    <section className="shelter-policy" data-testid="shelter-policy-panel">
      <div className="shelter-policy-head"><SlidersHorizontal size={16} /><div><span className="eyebrow">ADMINISTRATOR SETTINGS</span><h3>Shelter permissions & alerts</h3></div></div>
      <div className="shelter-policy-grid">
        {Object.entries(POLICY_OPTIONS).map(([key, config]) => (
          <fieldset key={key} data-testid={`shelter-policy-${key}`}>
            <legend>{config.label}</legend>
            {config.options.map(([value, label]) => (
              <label key={value}><input type="radio" name={key} value={value} checked={draft[key] === value} onChange={() => setDraft((current) => ({ ...current, [key]: value }))} data-testid={`shelter-policy-${key}-${value}`} /> {label}</label>
            ))}
          </fieldset>
        ))}
      </div>
      <button type="button" className="primary-button compact" disabled={!changed || saving} onClick={save} data-testid="shelter-policy-save">{saving ? <><span className="loader small" /> Saving…</> : "Save settings"}</button>
    </section>
  );
}

/**
 * Complete shelter area driven by server permissions: totals, list, editors, registration,
 * administrator settings and history. Every action is re-validated by the backend.
 */
export function ShelterWorkspace({ shelterData, prefix, onChanged, showPolicy = false }) {
  const { getToken } = useAuth();
  const [busyIds, setBusyIds] = useState(new Set());
  const [registering, setRegistering] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { data, error, reload } = shelterData;
  const refresh = async () => { await reload(); setRefreshKey((key) => key + 1); if (onChanged) await onChanged(); };
  const run = async (id, action) => {
    setBusyIds((current) => new Set(current).add(id));
    try { await action(); await refresh(); } catch (requestError) { toast.error(messageFromError(requestError)); } finally { setBusyIds((current) => { const next = new Set(current); next.delete(id); return next; }); }
  };
  const saveCapacity = (id, payload) => run(id, async () => { const { data: updated } = await apiRequest(getToken, "patch", `/shelters/${id}`, payload); toast.success(`${updated.name}: ${updated.available_spaces} of ${updated.capacity} spaces available.`); });
  const saveOccupancy = (id, payload) => run(id, async () => { const { data: updated } = await apiRequest(getToken, "patch", `/shelters/${id}/occupancy`, payload); toast.success(`${updated.name}: occupancy updated to ${updated.occupied} of ${updated.capacity}.`); });
  const verify = (id) => run(id, async () => { const { data: updated } = await apiRequest(getToken, "patch", `/shelters/${id}/verify`); toast.success(`${updated.name} marked as verified.`); });
  const assign = (id, teamId) => run(id, async () => { await apiRequest(getToken, "patch", `/shelters/${id}/assignment`, { team_id: teamId }); toast.success(teamId ? "Shelter assigned to rescue team." : "Shelter team assignment removed."); });

  if (error && !data) return <div className="directory-error" data-testid={`${prefix}-shelters-error`}><AlertTriangle /><p>{error}</p><button className="primary-button" onClick={reload} data-testid={`${prefix}-shelters-retry`}>Try again</button></div>;
  if (!data) return <div className="empty-state" data-testid={`${prefix}-shelters-loading`}><span className="loader" /> Loading shelters…</div>;
  const { shelters, permissions, teams = [], policy } = data;
  return (
    <div className="shelter-workspace" data-testid={`${prefix}-shelter-workspace`}>
      {showPolicy && permissions.can_edit_policy && <ShelterPolicyPanel policy={policy} onSaved={refresh} />}
      <ShelterTotals shelters={shelters} testId={`${prefix}-shelter-totals`} />
      <p className="shelter-origin-note" data-testid={`${prefix}-shelter-origin-note`}>{data.totals.registered} registered shelter{data.totals.registered === 1 ? "" : "s"} • {data.totals.demo} demo record{data.totals.demo === 1 ? "" : "s"} (demo records are not real shelter information)</p>
      {permissions.can_register && (registering
        ? <ShelterRegisterForm prefix={prefix} teams={teams} canChooseTeam={permissions.can_assign_team} memberTeamId={data.member_team_id} onCancel={() => setRegistering(false)} onRegistered={async () => { setRegistering(false); await refresh(); }} />
        : <button type="button" className="primary-button compact register-open" onClick={() => setRegistering(true)} data-testid={`${prefix}-shelter-register-open`}><Plus size={15} /> Register new shelter</button>)}
      {shelters.length === 0
        ? <div className="empty-state" data-testid={`${prefix}-shelters-empty`}>No registered shelters are available.</div>
        : <div className={`shelter-grid capacity${permissions.can_manage_capacity ? " manage" : ""}`} data-testid={`${prefix}-shelter-list`}>
            {shelters.map((shelter, index) => <ShelterCard key={shelter.id} shelter={shelter} index={index} prefix={prefix} permissions={permissions} teams={teams} busyIds={busyIds} onSaveCapacity={saveCapacity} onSaveOccupancy={saveOccupancy} onAssign={assign} onVerify={verify} refreshKey={refreshKey} />)}
          </div>}
    </div>
  );
}
