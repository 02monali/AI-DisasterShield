import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { MapPin, PackageCheck, Radio, Route, Users } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "../components/AppShell";
import { DisasterMap } from "../components/DisasterMap";
import { DashboardError } from "../components/DashboardError";
import { EvidenceButton } from "../components/EvidenceButton";
import { SeverityBadge, StatusBadge } from "../components/SeverityBadge";
import { apiRequest, messageFromError } from "../lib/api";

export default function RescueDashboard() {
  const { getToken } = useAuth();
  const [member, setMember] = useState(null); const [data, setData] = useState(null); const [mapData, setMapData] = useState(null); const [error, setError] = useState(null);
  const load = useCallback(() => { setError(null); return Promise.all([apiRequest(getToken, "get", "/me"), apiRequest(getToken, "get", "/dashboard/rescue"), apiRequest(getToken, "get", "/map-data")]).then(([me, dashboard, map]) => { setMember(me.data); setData(dashboard.data); setMapData(map.data); }).catch((e) => { const message = messageFromError(e); setError(message); toast.error(message); }); }, [getToken]);
  useEffect(() => { load(); }, [load]);
  const update = async (id, status) => { try { await apiRequest(getToken, "patch", `/incidents/${id}/status`, { status }); toast.success(`Incident ${id} updated.`); load(); } catch (e) { toast.error(messageFromError(e)); } };
  if (error) return <DashboardError message={error} retry={load} testId="rescue-dashboard-error" />;
  if (!member || !data) return <main className="state-page" data-testid="rescue-dashboard-loading"><span className="loader" /> Loading field operations…</main>;
  return <AppShell member={member}><div className="dashboard-title"><div><span className="eyebrow">FIELD OPERATIONS</span><h1 data-testid="rescue-dashboard-title">{data.team?.name || "Rescue Operations"}</h1><p>Assigned incidents, response actions and available field resources.</p></div><div className="unit-status" data-testid="rescue-team-status"><Radio /> {data.team?.status || "role assigned"}</div></div>
    <section className="metric-grid rescue-metrics"><article data-testid="rescue-assigned-count"><Route /><span>Assigned incidents</span><strong>{data.incidents.length}</strong></article><article data-testid="rescue-member-count"><Users /><span>Team personnel</span><strong>{data.team?.members || "—"}</strong></article><article data-testid="rescue-resource-count"><PackageCheck /><span>Resource categories</span><strong>{data.resources.length}</strong></article></section>
    <section className="dashboard-section"><div className="section-heading"><div><span className="eyebrow">ASSIGNED QUEUE</span><h2>Operational incidents</h2></div></div><div className="response-grid">{data.incidents.length === 0 ? <div className="empty-state" data-testid="rescue-empty-queue">No incidents are currently assigned to this unit.</div> : data.incidents.map((incident, index) => <article key={incident.id} data-testid={`rescue-incident-${index}`}><div className="response-top"><span className="incident-id">{incident.id}</span><SeverityBadge level={incident.severity} testId={`rescue-severity-${index}`} /></div><h3>{incident.disaster_type}</h3><p><MapPin size={15} /> {incident.location_name}</p><p>{incident.description}</p><EvidenceButton fileId={incident.photo_id} testId={`rescue-evidence-${index}`} /><StatusBadge status={incident.status} testId={`rescue-status-${index}`} /><div className="response-actions">{[["dispatching", "Acknowledge"], ["in_progress", "On scene"], ["resolved", "Complete"]].map(([status, label]) => <button data-testid={`rescue-${status}-${index}`} key={status} onClick={() => update(incident.id, status)} disabled={incident.status === "resolved"}>{label}</button>)}</div></article>)}</div></section>
    <section className="dashboard-section"><div className="section-heading"><div><span className="eyebrow">FIELD INVENTORY</span><h2>Emergency resources</h2></div></div><div className="resource-grid">{data.resources.map((resource, index) => <article data-testid={`rescue-resource-${index}`} key={resource.id}><PackageCheck /><div><h3>{resource.name}</h3><p>{resource.available} of {resource.quantity} {resource.unit} available</p></div><strong>{Math.round((resource.available / resource.quantity) * 100)}%</strong></article>)}</div></section>
    <div id="map"><DisasterMap data={mapData} /></div>
  </AppShell>;
}