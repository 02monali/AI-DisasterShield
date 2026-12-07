import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { AlertTriangle, CloudRain, MapPin, Navigation, ShieldCheck, Thermometer, Users } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "../components/AppShell";
import { DisasterMap } from "../components/DisasterMap";
import { EmergencyAiAssistant } from "../components/EmergencyAiAssistant";
import { EmergencyReportForm } from "../components/EmergencyReportForm";
import { DashboardError } from "../components/DashboardError";
import { EvidenceButton } from "../components/EvidenceButton";
import { RiskGauge } from "../components/RiskGauge";
import { SeverityBadge, StatusBadge } from "../components/SeverityBadge";
import { apiRequest, messageFromError } from "../lib/api";

export default function CitizenDashboard() {
  const { getToken } = useAuth();
  const [member, setMember] = useState(null);
  const [data, setData] = useState(null);
  const [mapData, setMapData] = useState(null);
  const [reporting, setReporting] = useState(false);
  const [error, setError] = useState(null);
  const load = useCallback(() => { setError(null); return Promise.all([apiRequest(getToken, "get", "/me"), apiRequest(getToken, "get", "/dashboard/citizen"), apiRequest(getToken, "get", "/map-data")]).then(([me, dashboard, map]) => { setMember(me.data); setData(dashboard.data); setMapData(map.data); }).catch((e) => { const message = messageFromError(e); setError(message); toast.error(message); }); }, [getToken]);
  useEffect(() => { load(); }, [load]);
  if (error) return <DashboardError message={error} retry={load} testId="citizen-dashboard-error" />;
  if (!member || !data) return <main className="state-page" data-testid="citizen-dashboard-loading"><span className="loader" /> Loading local risk picture…</main>;
  return (
    <AppShell member={member}>
      <div className="dashboard-title"><div><span className="eyebrow">CITIZEN SAFETY DASHBOARD</span><h1 data-testid="citizen-dashboard-title">Good to see you, {member.name?.split(" ")[0]}</h1><p>Local risk context, nearby verified resources and your incident reports.</p></div><button className="emergency-button large" data-testid="citizen-report-emergency-button" onClick={() => setReporting(true)}><AlertTriangle size={18} /> Report emergency</button></div>
      {data.weather ? <div className="weather-strip" data-testid="demo-weather-card"><div><CloudRain /><span>DEMO WEATHER • {data.weather.location}</span><b className="weather-condition" data-testid="weather-condition">{String(data.weather.condition || "unavailable").replaceAll("_", " ")}</b></div><div><Thermometer /><span>Temperature</span><b data-testid="weather-temperature">{data.weather.temperature_c ?? "—"}{data.weather.temperature_c != null && <small>°C</small>}</b></div><div><CloudRain /><span>Rainfall (24h)</span><b data-testid="weather-rainfall">{data.weather.rainfall_mm ?? "—"}{data.weather.rainfall_mm != null && <small>mm</small>}</b></div><div><Users /><span>Humidity</span><b data-testid="weather-humidity">{data.weather.humidity ?? "—"}{data.weather.humidity != null && <small>%</small>}</b></div></div> : <section className="data-unavailable" data-testid="demo-weather-unavailable"><CloudRain /><div><span className="eyebrow">DEMO WEATHER UNAVAILABLE</span><h2>Weather record not available</h2><p>The dashboard remains operational. No live-weather inference has been substituted.</p></div></section>}
      {data.risk ? <RiskGauge risk={data.risk} /> : <section className="data-unavailable" data-testid="risk-assessment-unavailable"><AlertTriangle /><div><span className="eyebrow">RISK ASSESSMENT UNAVAILABLE</span><h2>No current demonstration assessment</h2><p>Review verified authority guidance; AI DisasterShield will not invent a replacement score.</p></div></section>}
      <section className="dashboard-section" data-testid="nearby-incidents-section"><div className="section-heading"><div><span className="eyebrow">NEARBY ACTIVITY</span><h2>Reported incidents</h2></div><span className="sample-label">SAMPLE + VERIFIED</span></div><div className="incident-card-grid">{data.nearby_incidents.map((incident, index) => <article key={incident.id} data-testid={`nearby-incident-${index}`}><div><span className="incident-id">{incident.id}</span><SeverityBadge level={incident.severity} testId={`nearby-severity-${index}`} /></div><h3>{incident.disaster_type}</h3><p><MapPin size={14} /> {incident.location_name}</p><StatusBadge status={incident.status} testId={`nearby-status-${index}`} /></article>)}</div></section>
      <section className="dashboard-section" data-testid="verified-shelters-section"><div className="section-heading"><div><span className="eyebrow">DEMO SAFE ZONES</span><h2>Nearby relief centres</h2></div><span className="sample-label">DEMO DATA • NOT LIVE CAPACITY</span></div><div className="shelter-grid">{data.shelters.map((shelter, index) => <article key={shelter.id} data-testid={`shelter-${index}`}><ShieldCheck /><div><span className="demo-card-label" data-testid={`shelter-demo-label-${index}`}>DEMO DATA • NOT LIVE CAPACITY</span><h3>{shelter.name}</h3><p>{shelter.address}</p><span><Users size={14} /> {shelter.available_spaces} sample spaces</span></div><button data-testid={`shelter-directions-${index}`} onClick={() => window.open(`https://www.openstreetmap.org/?mlat=${shelter.latitude}&mlon=${shelter.longitude}#map=16/${shelter.latitude}/${shelter.longitude}`, "_blank", "noopener,noreferrer")} aria-label={`View ${shelter.name} on map`} title="View on map"><Navigation /></button></article>)}</div></section>
      <section className="dashboard-section" data-testid="my-reports-section"><div className="section-heading"><div><span className="eyebrow">MY REPORTS</span><h2>Incident status tracking</h2></div></div>{data.my_reports.length === 0 ? <div className="empty-state" data-testid="my-reports-empty">No incidents submitted from this account.</div> : <div className="incident-list compact-list">{data.my_reports.map((incident, index) => <article key={incident.id} data-testid={`my-report-${index}`}><span className="incident-type">{incident.disaster_type}</span><div><h3>{incident.id}</h3><p>{incident.location_name}</p>{incident.photo_id && !incident.evidence_deleted_at ? <EvidenceButton fileId={incident.photo_id} testId={`my-report-evidence-${index}`} /> : incident.evidence_deleted_at ? <span className="deleted-evidence" data-testid={`my-report-evidence-deleted-${index}`}>Evidence deleted by policy</span> : null}</div><SeverityBadge level={incident.severity} testId={`my-report-severity-${index}`} /><StatusBadge status={incident.status} testId={`my-report-status-${index}`} /></article>)}</div>}</section>
      <div id="map"><DisasterMap data={mapData} /></div>
      <EmergencyAiAssistant />
      {reporting && <div className="modal-backdrop" data-testid="incident-report-modal"><div className="modal-panel"><EmergencyReportForm onClose={() => setReporting(false)} onCreated={load} /></div></div>}
    </AppShell>
  );
}