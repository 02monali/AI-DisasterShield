import { useState } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer } from "react-leaflet";
import { Layers3, MapPin, ShieldCheck } from "lucide-react";
import "leaflet/dist/leaflet.css";
import { SeverityBadge } from "./SeverityBadge";

const riskColors = { Critical: "#ef4444", High: "#f97316", Moderate: "#f59e0b", Low: "#10b981" };

export const DisasterMap = ({ data, height = 500 }) => {
  const [layers, setLayers] = useState({ incidents: true, shelters: true, risks: true });
  const toggle = (key) => setLayers((current) => ({ ...current, [key]: !current[key] }));
  return (
    <section className="map-shell" data-testid="disaster-map-section">
      <div className="map-toolbar">
        <div><span className="eyebrow"><Layers3 size={13} /> TACTICAL GIS</span><h2 data-testid="map-title">Disaster Operations Map</h2></div>
        <div className="layer-controls">
          {[
            ["incidents", "Incidents"], ["shelters", "Shelters"], ["risks", "Risk zones"],
          ].map(([key, label]) => (
            <label key={key} className={layers[key] ? "active" : ""} data-testid={`map-layer-${key}-control`}>
              <input data-testid={`map-layer-${key}-toggle`} type="checkbox" checked={layers[key]} onChange={() => toggle(key)} /> {label}
            </label>
          ))}
        </div>
      </div>
      <MapContainer center={[18.65, 73.9]} zoom={8} scrollWheelZoom style={{ height }} data-testid="leaflet-map-canvas">
        <TileLayer attribution='&copy; OpenStreetMap contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        {layers.risks && (data?.risks || []).map((risk) => (
          <CircleMarker key={risk.id} center={[risk.latitude, risk.longitude]} radius={18} pathOptions={{ color: riskColors[risk.level], fillColor: riskColors[risk.level], fillOpacity: 0.23, weight: 2 }}>
            <Popup><div className="map-popup"><b>{risk.location}</b><SeverityBadge level={risk.level} testId={`map-risk-${risk.id}`} /><span>Risk score: {risk.score}/100</span><small>{risk.data_origin === "sample" ? "Demonstration assessment" : "Operator assessment"}</small></div></Popup>
          </CircleMarker>
        ))}
        {layers.incidents && (data?.incidents || []).map((incident) => (
          <CircleMarker key={incident.id} center={[incident.latitude, incident.longitude]} radius={9} pathOptions={{ color: riskColors[incident.severity], fillColor: riskColors[incident.severity], fillOpacity: 0.9, weight: 2 }}>
            <Popup><div className="map-popup"><b><MapPin size={14} /> {incident.disaster_type}</b><span>{incident.location_name}</span><SeverityBadge level={incident.severity} testId={`map-incident-${incident.id}`} /><small>{incident.data_origin === "sample" ? "SAMPLE INCIDENT" : incident.verified ? "VERIFIED REPORT" : "UNVERIFIED REPORT"}</small></div></Popup>
          </CircleMarker>
        ))}
        {layers.shelters && (data?.shelters || []).map((shelter) => (
          <CircleMarker key={shelter.id} center={[shelter.latitude, shelter.longitude]} radius={7} pathOptions={{ color: "#00f0ff", fillColor: "#0284c7", fillOpacity: 1, weight: 2 }}>
            <Popup><div className="map-popup"><b><ShieldCheck size={14} /> {shelter.name}</b><span>{shelter.available_spaces} of {shelter.capacity} spaces available{shelter.availability_status === "full" ? " • FULL" : ""}</span><small>{shelter.occupied ?? Math.max((shelter.capacity || 0) - (shelter.available_spaces || 0), 0)} occupied • {shelter.capacity_source === "administrator_update" ? "Updated by command centre" : "Demonstration shelter record"}</small></div></Popup>
          </CircleMarker>
        ))}
      </MapContainer>
      <div className="map-legend" data-testid="map-legend"><span><i className="critical" /> Critical</span><span><i className="high" /> High</span><span><i className="moderate" /> Moderate</span><span><i className="shelter" /> Shelter</span></div>
    </section>
  );
};