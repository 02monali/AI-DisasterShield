import { useEffect, useState } from "react";
import { useAuth } from "@clerk/react";
import { Navigate } from "react-router-dom";
import { apiRequest } from "../lib/api";

export default function RoleGateway() {
  const { getToken } = useAuth();
  const [role, setRole] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => { apiRequest(getToken, "get", "/me").then(({ data }) => setRole(data.role)).catch(() => setError(true)); }, [getToken]);
  if (error) return <main className="state-page" data-testid="gateway-error-message">We could not load your access profile. Please sign out and try again.</main>;
  if (!role) return <main className="state-page" data-testid="gateway-loading-message"><span className="loader" /> Establishing secure command access…</main>;
  return <Navigate replace to={role === "administrator" ? "/admin" : role === "rescue" ? "/rescue" : "/citizen"} />;
}