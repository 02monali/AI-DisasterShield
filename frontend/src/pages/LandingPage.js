import { useEffect, useState } from "react";
import { PublicAuthSwitch } from "../components/auth/ClerkAuthProvider";
import { Link } from "react-router-dom";
import { Activity, ArrowRight, Bot, CloudRain, Map, Radio, Shield, ShieldAlert, Siren, Waves } from "lucide-react";
import axios from "axios";
import { API } from "../lib/api";
import { SeverityBadge, StatusBadge } from "../components/SeverityBadge";

const capabilities = [
  { icon: Activity, title: "Explainable risk intelligence", text: "Transparent weighted assessment shows exactly how rainfall, terrain, drainage and history contribute to a 0–100 score." },
  { icon: Map, title: "Operational GIS picture", text: "Incidents, verified shelters and risk stations share one interactive map for faster situational awareness." },
  { icon: Bot, title: "Trilingual safety guidance", text: "GPT 5.6 Terra provides structured preparedness guidance in English, Hindi and Marathi without inventing official alerts." },
];

export default function LandingPage() {
  const [overview, setOverview] = useState(null);
  const [overviewError, setOverviewError] = useState(false);
  const loadOverview = () => axios.get(`${API}/public/overview`).then(({ data }) => { setOverview(data); setOverviewError(false); }).catch(() => setOverviewError(true));
  useEffect(() => { loadOverview(); }, []);
  return (
    <div className="landing-page">
      <div className="public-ticker" data-testid="public-demo-disclaimer"><Radio size={14} /> DEMONSTRATION GRID • Seeded risk and weather records are not live official data</div>
      <header className="public-nav">
        <Link to="/" className="brand" data-testid="public-brand-link"><span className="brand-mark"><Shield size={20} /><i /></span><span>AI <b>DISASTERSHIELD</b></span></Link>
        <nav data-testid="public-navigation"><a data-testid="public-capabilities-link" href="#capabilities">Capabilities</a><a data-testid="public-risk-link" href="#risk">Risk grid</a></nav>
        <div className="public-actions"><PublicAuthSwitch
          signedOut={<><Link className="nav-login" data-testid="public-login-link" to="/sign-in">Sign in</Link><Link className="primary-button compact" data-testid="public-register-link" to="/sign-up">Create account</Link></>}
          signedIn={<><Link className="primary-button compact" data-testid="public-open-dashboard-link" to="/app">Open command centre <ArrowRight size={16} /></Link></>}
        /></div>
      </header>
      <main>
        <section className="hero-section" data-testid="landing-hero-section">
          <div className="hero-backdrop" />
          <div className="hero-content">
            <div className="hero-status" data-testid="hero-operational-status"><span><i /> GRID OPERATIONAL</span><span>WESTERN INDIA • DEMO</span></div>
            <span className="eyebrow"><ShieldAlert size={14} /> HYPERLOCAL DISASTER INTELLIGENCE</span>
            <h1 data-testid="hero-title">Predict Early.<br /><em>Respond Faster.</em><br />Save Lives.</h1>
            <p data-testid="hero-description">A unified disaster command platform for citizens, rescue teams and authorities—combining transparent risk assessment, field reporting and coordinated response.</p>
            <div className="hero-actions"><Link className="emergency-button large" data-testid="hero-report-emergency-link" to="/report"><Siren size={18} /> Report Emergency</Link><Link className="secondary-button large" data-testid="hero-command-center-link" to="/app">Explore command centre <ArrowRight size={18} /></Link></div>
            <p className="hero-safety" data-testid="hero-safety-message">Explainable DEMO risk assessment—not a real-time prediction service. For immediate danger, use emergency services published by your local authority.</p>
          </div>
          <div className="hero-telemetry" data-testid="hero-telemetry-panel"><div><CloudRain /><span>DEMO RAINFALL</span><b>82 mm</b></div><div><Waves /><span>ACTIVE REPORTS</span><b>{overview?.incidents?.filter((i) => i.status !== "resolved").length ?? "—"}</b></div><div><Activity /><span>GRID STATUS</span><b>READY</b></div></div>
        </section>

        <section className="risk-pulse" id="risk" data-testid="public-risk-overview">
          <div className="section-intro"><span className="eyebrow">LIVE PRODUCT DEMONSTRATION</span><h2>Hyperlocal risk pulse</h2><p>Explainable sample assessments across Maharashtra test locations.</p></div>
          {overviewError && <div className="inline-warning" data-testid="public-overview-error">The demonstration grid could not be loaded. <button data-testid="public-overview-retry-button" onClick={loadOverview}>Try again</button></div>}
          <div className="risk-station-grid">
            {(overview?.risks || []).map((risk, index) => <article className="risk-station" key={risk.id} data-testid={`public-risk-station-${index}`}><div className="station-top"><span>0{index + 1} / STATION</span><SeverityBadge level={risk.level} testId={`public-risk-level-${index}`} /></div><h3>{risk.location}</h3><div className="station-score"><strong data-testid={`public-risk-score-${index}`}>{risk.score}</strong><span>/ 100<br />RISK SCORE</span></div><div className="station-line"><i style={{ width: `${risk.score}%` }} /></div><small>{risk.method}</small></article>)}
          </div>
        </section>

        <section className="capability-band" id="capabilities" data-testid="capabilities-section">
          <div className="section-intro"><span className="eyebrow">ONE COORDINATED PICTURE</span><h2>Built for the first critical hour</h2></div>
          <div className="capability-grid">{capabilities.map(({ icon: Icon, title, text }, index) => <article key={title} data-testid={`capability-${index}`}><span className="capability-number">0{index + 1}</span><Icon /><h3>{title}</h3><p>{text}</p></article>)}</div>
        </section>

        <section className="incident-band" data-testid="public-incident-overview">
          <div className="section-intro"><span className="eyebrow">SAMPLE OPERATIONS FEED</span><h2>Incident response status</h2></div>
          <div className="incident-list">{(overview?.incidents || []).map((incident, index) => <article key={incident.id} data-testid={`public-incident-${index}`}><span className="incident-type">{incident.disaster_type}</span><div><h3>{incident.location_name}</h3><p>{incident.description}</p></div><SeverityBadge level={incident.severity} testId={`public-incident-severity-${index}`} /><StatusBadge status={incident.status} testId={`public-incident-status-${index}`} /></article>)}</div>
        </section>

        <section className="cta-band" data-testid="landing-cta-section"><div><span className="eyebrow">COORDINATE WITH CONFIDENCE</span><h2>Turn field reports into a shared operational picture.</h2></div><Link to="/sign-up" className="primary-button" data-testid="landing-final-cta-link">Enter AI DisasterShield <ArrowRight size={18} /></Link></section>
      </main>
      <footer data-testid="public-footer"><span>AI DisasterShield</span><p>Preparedness intelligence and coordination software. Not an official forecasting or dispatch authority.</p></footer>
    </div>
  );
}