import { SignIn, SignUp } from "@clerk/react";
import { Link } from "react-router-dom";
import { Shield, ShieldCheck } from "lucide-react";
import { AuthRequired } from "../components/auth/ClerkAuthProvider";

export default function AuthPage({ mode }) {
  return (
    <main className="auth-page" data-testid={`${mode}-page`}>
      <Link to="/" className="brand auth-brand" data-testid={`${mode}-back-home-link`}><span className="brand-mark"><Shield size={20} /><i /></span><span>AI <b>DISASTERSHIELD</b></span></Link>
      <section className="auth-story" data-testid="auth-brand-story"><div><span className="eyebrow">SECURE ACCESS GRID</span><h1>One identity.<br />Role-specific operations.</h1><p>Citizens report and track incidents. Rescue teams coordinate assignments. Administrators manage the full response picture.</p><ul><li><ShieldCheck /> Managed account security</li><li><ShieldCheck /> Server-enforced role permissions</li><li><ShieldCheck /> Protected incident evidence</li></ul></div></section>
      <section className="auth-form-column" data-testid="auth-form-container"><AuthRequired compact>{mode === "sign-in" ? <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /> : <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" />}</AuthRequired></section>
    </main>
  );
}