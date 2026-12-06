import { ShieldAlert } from "lucide-react";
import { SeverityBadge } from "./SeverityBadge";

export const RiskGauge = ({ risk }) => {
  if (!risk) return null;
  return (
    <section className="risk-panel" data-testid="local-risk-panel">
      <div className="section-heading">
        <div><span className="eyebrow">EXPLAINABLE RISK ENGINE</span><h2 data-testid="risk-location-name">{risk.location}</h2></div>
        <SeverityBadge level={risk.level} testId="risk-level-badge" />
      </div>
      <div className="risk-grid">
        <div className="risk-ring" style={{ "--risk": `${risk.score * 3.6}deg` }} data-testid="risk-score-gauge">
          <div><strong data-testid="risk-score-gauge-value">{risk.score}</strong><span>/ 100</span></div>
        </div>
        <div className="factor-list">
          {(risk.factors || []).map((factor, index) => (
            <div className="factor-row" key={factor.name} data-testid={`risk-factor-${index}`}>
              <div><span>{factor.name}</span><b>{factor.input}</b></div>
              <div className="factor-track"><i style={{ width: `${(factor.contribution / factor.maximum) * 100}%` }} /></div>
              <small>+{factor.contribution} / {factor.maximum}</small>
            </div>
          ))}
        </div>
      </div>
      <div className="method-note" data-testid="risk-method-note"><ShieldAlert size={16} /> {risk.method}</div>
    </section>
  );
};