import { Show } from "@clerk/react";
import { Link, Navigate } from "react-router-dom";
import { ArrowLeft, Shield } from "lucide-react";
import { EmergencyReportForm } from "../components/EmergencyReportForm";

export default function ReportPage() {
  return <><Show when="signed-out"><Navigate to="/sign-in" replace /></Show><Show when="signed-in"><main className="standalone-report" data-testid="standalone-report-page"><header><Link to="/app" className="brand" data-testid="report-page-brand-link"><span className="brand-mark"><Shield size={20} /><i /></span><span>AI <b>DISASTERSHIELD</b></span></Link><Link to="/app" data-testid="report-back-dashboard-link"><ArrowLeft size={16} /> Back to dashboard</Link></header><div className="report-page-grid"><section><span className="eyebrow">FIELD REPORTING PROTOCOL</span><h1>Share what you can safely observe.</h1><p>Your report enters the command centre for verification and tracking. It does not automatically dispatch responders.</p><ul><li>Move away from immediate danger first.</li><li>Do not enter floodwater or unstable areas.</li><li>Use accurate location details when safe.</li><li>Never delay contacting locally published emergency services.</li></ul></section><EmergencyReportForm onClose={() => window.location.assign("/app")} /></div></main></Show></>;
}