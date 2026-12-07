import { useEffect, useState } from "react";
import { BedDouble, Navigation, ShieldCheck, Users } from "lucide-react";

const STATUS_LABELS = { available: "Spaces available", limited: "Limited spaces", full: "Full" };

function figures(shelter) {
  const capacity = Number(shelter.capacity) || 0;
  const occupied = Math.min(Math.max(Number(shelter.occupied ?? capacity - (Number(shelter.available_spaces) || 0)) || 0, 0), capacity);
  const available = capacity - occupied;
  const percent = capacity ? Math.round((occupied / capacity) * 100) : 100;
  const status = shelter.availability_status || (available === 0 ? "full" : available / (capacity || 1) < 0.2 ? "limited" : "available");
  return { capacity, occupied, available, percent, status };
}

function sourceLabel(shelter) {
  if (shelter.capacity_source === "administrator_update") {
    const when = shelter.updated_at ? new Date(shelter.updated_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
    return `UPDATED BY COMMAND CENTRE${when ? ` • ${when}` : ""}`;
  }
  return "DEMO DATA • NOT LIVE CAPACITY";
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

function CapacityEditor({ shelter, index, prefix, onSave, busy }) {
  const [capacity, setCapacity] = useState(String(shelter.capacity ?? ""));
  const [occupied, setOccupied] = useState(String(shelter.occupied ?? ""));
  useEffect(() => { setCapacity(String(shelter.capacity ?? "")); setOccupied(String(shelter.occupied ?? "")); }, [shelter.capacity, shelter.occupied]);
  const cap = Number(capacity);
  const occ = Number(occupied);
  const invalid = capacity === "" || occupied === "" || !Number.isInteger(cap) || !Number.isInteger(occ) || cap < 1 || occ < 0 || occ > cap;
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

export function ShelterCapacityList({ shelters, prefix = "shelter", manage = false, onSave, busyIds = new Set() }) {
  if (!shelters?.length) return <div className="empty-state" data-testid={`${prefix}-shelters-empty`}>No registered shelters are available.</div>;
  return (
    <div className={`shelter-grid capacity${manage ? " manage" : ""}`} data-testid={`${prefix}-shelter-list`}>
      {shelters.map((shelter, index) => {
        const f = figures(shelter);
        return (
          <article key={shelter.id} className={`status-${f.status}`} data-testid={prefix === "shelter" ? `shelter-${index}` : `${prefix}-shelter-${index}`}>
            <ShieldCheck />
            <div>
              <span className={shelter.capacity_source === "administrator_update" ? "demo-card-label updated" : "demo-card-label"} data-testid={`${prefix}-shelter-source-${index}`}>{sourceLabel(shelter)}</span>
              <h3>{shelter.name}</h3>
              <p>{shelter.address}</p>
              <div className="capacity-head"><strong className={`availability ${f.status}`} data-testid={`${prefix}-shelter-status-${index}`}>{STATUS_LABELS[f.status]}</strong><small>{f.percent}% occupied</small></div>
              <div className="capacity-bar" role="progressbar" aria-label={`${shelter.name} occupancy`} aria-valuemin={0} aria-valuemax={f.capacity} aria-valuenow={f.occupied}><i style={{ width: `${f.percent}%` }} /></div>
              <dl className="capacity-figures">
                <div><dt><BedDouble size={12} /> Capacity</dt><dd data-testid={`${prefix}-shelter-capacity-${index}`}>{f.capacity}</dd></div>
                <div><dt><Users size={12} /> Occupied</dt><dd data-testid={`${prefix}-shelter-occupied-${index}`}>{f.occupied}</dd></div>
                <div><dt>Available</dt><dd className="available" data-testid={`${prefix}-shelter-available-${index}`}>{f.available}</dd></div>
              </dl>
              {manage && <CapacityEditor shelter={{ ...shelter, capacity: f.capacity, occupied: f.occupied }} index={index} prefix={prefix} onSave={onSave} busy={busyIds.has(shelter.id)} />}
            </div>
            <button type="button" data-testid={`${prefix}-shelter-directions-${index}`} onClick={() => window.open(`https://www.openstreetmap.org/?mlat=${shelter.latitude}&mlon=${shelter.longitude}#map=16/${shelter.latitude}/${shelter.longitude}`, "_blank", "noopener,noreferrer")} aria-label={`View ${shelter.name} on map`} title="View on map"><Navigation size={16} /></button>
          </article>
        );
      })}
    </div>
  );
}
