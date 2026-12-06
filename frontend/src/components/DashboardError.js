import { AlertTriangle, RotateCcw } from "lucide-react";
import { Link } from "react-router-dom";

export const DashboardError = ({ message, retry, testId }) => (
  <main className="state-page error-state" data-testid={testId}>
    <AlertTriangle />
    <h1>Access interrupted</h1>
    <p>{message}</p>
    <div>
      <button className="primary-button" data-testid={`${testId}-retry-button`} onClick={retry}><RotateCcw size={16} /> Try again</button>
      <Link className="secondary-button" data-testid={`${testId}-gateway-link`} to="/app">Open my dashboard</Link>
    </div>
  </main>
);