const colorMap = {
  Critical: "critical",
  High: "high",
  Moderate: "moderate",
  Low: "low",
};

export const SeverityBadge = ({ level, testId }) => (
  <span className={`severity-badge ${colorMap[level] || "moderate"}`} data-testid={testId}>
    <span className="severity-dot" /> {level}
  </span>
);

export const StatusBadge = ({ status, testId }) => (
  <span className={`status-badge status-${status}`} data-testid={testId}>{String(status).replace("_", " ")}</span>
);