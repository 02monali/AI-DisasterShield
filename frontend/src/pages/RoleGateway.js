import { useCallback, useEffect, useState } from "react";
import { SignOutButton, useAuth } from "@clerk/react";
import { LogOut, RotateCcw } from "lucide-react";
import { Link, Navigate } from "react-router-dom";
import { apiRequest, messageFromError } from "../lib/api";

export default function RoleGateway() {
  const { getToken } = useAuth();
  const [role, setRole] = useState(null);
  const [error, setError] = useState(null);
  const load = useCallback(() => { setError(null); setRole(null); apiRequest(getToken, "get", "/me").then(({ data }) => setRole(data.role)).catch((requestError) => setError(messageFromError(requestError))); }, [getToken]);
  useEffect(() => { load(); }, [load]);
  if (error) return <main className="state-page error-state" data-testid="gateway-error-message"><h1>Access profile unavailable</h1><p>{error}</p><div><button className="primary-button" data-testid="gateway-retry-button" onClick={load}><RotateCcw size={16} /> Try again</button><SignOutButton redirectUrl="/"><button className="secondary-button" data-testid="gateway-signout-button"><LogOut size={16} /> Sign out</button></SignOutButton><Link className="secondary-button" data-testid="gateway-home-link" to="/">Public overview</Link></div></main>;
  if (!role) return <main className="state-page" data-testid="gateway-loading-message"><span className="loader" /> Establishing secure command access…</main>;
  return <Navigate replace to={role === "administrator" ? "/admin" : role === "rescue" ? "/rescue" : "/citizen"} />;
}