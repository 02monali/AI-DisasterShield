import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { ClerkProvider, Show, useAuth } from "@clerk/react";
import { dark } from "@clerk/ui/themes";

const appearance = {
  theme: dark,
  captcha: { theme: "dark" },
  variables: {
    colorPrimary: "#00F0FF",
    colorPrimaryForeground: "#06101D",
    colorBackground: "#0E1726",
    colorForeground: "#F8FAFC",
    colorInput: "#111A2E",
    colorInputForeground: "#F8FAFC",
    colorBorder: "rgba(56, 189, 248, 0.28)",
    fontFamily: "'Manrope', sans-serif",
    borderRadius: "8px",
  },
};

const BACKEND_URL = process.env.REACT_APP_BACKEND_URL;
const REQUEST_TIMEOUT_MS = 8000;
const MAX_ATTEMPTS = 12; // ~1 minute with backoff: covers a waking or reloading preview backend

const AuthStatusContext = createContext({ status: "loading", retry: () => {} });
export const useAuthStatus = () => useContext(AuthStatusContext);

// Set when a signed-in user signs out, so protected pages send them home instead of to sign-in.
let signedOutIntentionally = false;

export default function ClerkAuthProvider({ children }) {
  const navigate = useNavigate();
  const [config, setConfig] = useState(null);
  const [status, setStatus] = useState("loading");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer;
    const load = async (attempt = 0) => {
      const controller = new AbortController();
      const abortTimer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
      try {
        const response = await fetch(`${BACKEND_URL}/api/clerk/config`, { signal: controller.signal, cache: "no-store" });
        if (response.ok) {
          const cfg = await response.json();
          if (cfg.enabled && cfg.publishable_key) {
            if (!cancelled) { setConfig(cfg); setStatus("ready"); }
            return;
          }
        }
      } catch {
        // Network failure or timeout: retry below.
      } finally {
        clearTimeout(abortTimer);
      }
      if (cancelled) return;
      if (attempt + 1 >= MAX_ATTEMPTS) {
        setStatus("unavailable");
        return;
      }
      timer = setTimeout(() => load(attempt + 1), Math.min(1000 * (attempt + 1), 6000));
    };
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [reloadKey]);

  const retry = useCallback(() => { setStatus("loading"); setReloadKey((k) => k + 1); }, []);
  const value = { status, retry };

  if (!config) return <AuthStatusContext.Provider value={value}>{children}</AuthStatusContext.Provider>;
  return (
    <AuthStatusContext.Provider value={value}>
      <ClerkProvider
        publishableKey={config.publishable_key}
        proxyUrl={config.proxy_url || undefined}
        appearance={appearance}
        routerPush={(to) => navigate(to)}
        routerReplace={(to) => navigate(to, { replace: true })}
        signInUrl="/sign-in"
        signUpUrl="/sign-up"
        signInFallbackRedirectUrl="/app"
        signUpFallbackRedirectUrl="/app"
        afterSignOutUrl="/"
      >
        {children}
      </ClerkProvider>
    </AuthStatusContext.Provider>
  );
}

function AuthPending({ compact }) {
  const { status, retry } = useAuthStatus();
  const className = compact ? "auth-pending compact" : "state-page error-state";
  if (status === "unavailable") return (
    <div className={className} data-testid="auth-unavailable-message" role="alert">
      <p>Secure sign-in could not be reached. Check your connection and try again.</p>
      <div>
        <button type="button" className="primary-button" data-testid="auth-retry-button" onClick={retry}>Try again</button>
        {!compact && <Link className="secondary-button" data-testid="auth-unavailable-home-link" to="/">Back to home</Link>}
      </div>
    </div>
  );
  return <div className={compact ? "auth-pending compact" : "state-page"} data-testid="auth-loading-message"><span className="loader" /> Connecting secure identity…</div>;
}

/** Renders children only once Clerk is ready; otherwise a loading / retry state. */
export function AuthRequired({ children, compact = false }) {
  const { status } = useAuthStatus();
  return status === "ready" ? children : <AuthPending compact={compact} />;
}

function SignedInGate({ children }) {
  const { isLoaded, isSignedIn } = useAuth();
  const wasSignedIn = useRef(false);
  if (!isLoaded) return <div className="state-page" data-testid="auth-session-loading"><span className="loader" /> Checking your session…</div>;
  if (isSignedIn) {
    wasSignedIn.current = true;
    signedOutIntentionally = false;
    return children;
  }
  const goHome = wasSignedIn.current || signedOutIntentionally;
  signedOutIntentionally = false;
  return <Navigate to={goHome ? "/" : "/sign-in"} replace />;
}

/** Protected route: requires a ready identity service and a signed-in user (roles are enforced by the backend). */
export function Protected({ children }) {
  return <AuthRequired><SignedInGate>{children}</SignedInGate></AuthRequired>;
}

/** Marks the next signed-out transition as a deliberate sign-out (used by explicit sign-out buttons). */
export function markSignOut() {
  signedOutIntentionally = true;
}

/** Public-page switch: uses Clerk state when available, otherwise shows the signed-out variant. */
export function PublicAuthSwitch({ signedIn, signedOut }) {
  const { status } = useAuthStatus();
  if (status !== "ready") return signedOut;
  return <><Show when="signed-out">{signedOut}</Show><Show when="signed-in">{signedIn}</Show></>;
}
