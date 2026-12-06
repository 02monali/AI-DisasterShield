import { Link, NavLink } from "react-router-dom";
import { UserButton } from "@clerk/react";
import { AlertTriangle, Gauge, MapPinned, Radio, Shield } from "lucide-react";

const roleRoutes = { citizen: "/citizen", rescue: "/rescue", administrator: "/admin" };

export const AppShell = ({ member, children, onMapClick }) => (
  <div className="app-shell">
    <header className="command-header">
      <Link to="/app" className="brand" data-testid="nav-brand-logo"><span className="brand-mark"><Shield size={20} /><i /></span><span>AI <b>DISASTERSHIELD</b></span></Link>
      <div className="ops-status" data-testid="system-operational-status"><i /> SYSTEM OPERATIONAL <span>• DEMO GRID</span></div>
      <nav className="desktop-nav" data-testid="dashboard-navigation">
        <NavLink data-testid="nav-dashboard-link" to={roleRoutes[member.role] || "/app"}><Gauge size={16} /> Dashboard</NavLink>
        <button data-testid="nav-map-link" aria-label="Open disaster operations map" onClick={() => { onMapClick?.(); window.setTimeout(() => document.getElementById("map")?.scrollIntoView({ behavior: "smooth", block: "start" }), onMapClick ? 220 : 80); }}><MapPinned size={16} /> <span>Map</span></button>
      </nav>
      <div className="header-actions">
        {member.role === "citizen" && <Link to="/report" className="emergency-button" data-testid="nav-quick-sos-btn"><AlertTriangle size={16} /> Report Emergency</Link>}
        <div className="identity" data-testid="signed-in-user-role"><span>{member.name}</span><small>{member.role}</small></div>
        <UserButton />
      </div>
    </header>
    <div className="demo-strip" data-testid="demo-data-strip"><Radio size={14} /> DEMO DATA: weather, risk stations, shelters, incidents, rescue teams and resources are simulated records—not live authority data.</div>
    <main className="dashboard-main">{children}</main>
  </div>
);