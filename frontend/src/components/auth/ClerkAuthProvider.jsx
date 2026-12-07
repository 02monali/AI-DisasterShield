import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ClerkProvider } from "@clerk/react";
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

export default function ClerkAuthProvider({ children }) {
  const navigate = useNavigate();
  const [config, setConfig] = useState(null);
  const [unavailable, setUnavailable] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer;
    const load = async (attempt = 0) => {
      const controller = new AbortController();
      const abortTimer = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch(`${BACKEND_URL}/api/clerk/config`, { signal: controller.signal, cache: "no-store" });
        if (response.ok) {
          const cfg = await response.json();
          if (cfg.enabled && cfg.publishable_key) {
            if (!cancelled) setConfig(cfg);
            return;
          }
        }
      } catch {
        // Network failure or timeout: retry below.
      } finally {
        clearTimeout(abortTimer);
      }
      if (cancelled) return;
      if (attempt >= 9) {
        setUnavailable(true);
        return;
      }
      timer = setTimeout(() => load(attempt + 1), Math.min(1000 * (attempt + 1), 4000));
    };
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [reloadKey]);

  if (unavailable) return (
    <main className="state-page error-state" data-testid="auth-unavailable-message">
      <p>Secure sign-in could not be reached. Check your connection and try again.</p>
      <button type="button" className="primary-button" data-testid="auth-retry-button" onClick={() => { setUnavailable(false); setReloadKey((k) => k + 1); }}>Try again</button>
    </main>
  );
  if (!config) return <main className="state-page" data-testid="auth-loading-message"><span className="loader" /> Connecting secure identity…</main>;
  return (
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
  );
}