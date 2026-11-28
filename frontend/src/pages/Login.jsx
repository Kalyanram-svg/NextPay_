import { AlertCircle, Eye, EyeOff, Info, Loader2 } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import NextPayLogo from "../components/NextPayLogo";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../services/api";
import "./auth.css";

// NextPay sign-in / register. Styled only by the scoped np-auth-* classes in auth.css (fixed blue palette),
// so these pages never follow the in-app light/dark theme and change no global styles.

export function AuthShell({ title, subtitle, children, footer }) {
  return (
    <div className="np-auth" data-testid="auth-shell">
      <div className="np-auth-wrap">
        <div className="np-auth-brand">
          <NextPayLogo className="h-10 w-10" />
          <span className="np-auth-brand-name">NextPay</span>
        </div>
        <p className="np-auth-tagline">Credit risk and financial behaviour analytics</p>
        <div className="np-auth-card">
          <h1 className="np-auth-title">{title}</h1>
          <p className="np-auth-subtitle">{subtitle}</p>
          {children}
        </div>
        <p className="np-auth-footer">{footer}</p>
      </div>
    </div>
  );
}

export function AuthAlert({ tone = "error", children }) {
  const Icon = tone === "info" ? Info : AlertCircle;
  return (
    <div className={`np-auth-alert ${tone === "info" ? "np-auth-alert-info" : ""}`} role={tone === "error" ? "alert" : "status"}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div>{children}</div>
    </div>
  );
}

export function AuthField({ label, htmlFor, hint, error, children }) {
  return (
    <div>
      <label htmlFor={htmlFor} className="np-auth-label">{label}</label>
      {children}
      {error ? <p className="np-auth-error" id={`${htmlFor}-error`}>{error}</p> : hint ? <p className="np-auth-hint">{hint}</p> : null}
    </div>
  );
}

export function AuthInput({ id, error, className = "", ...rest }) {
  return (
    <input id={id} aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined}
      className={`np-auth-input ${error ? "np-auth-input-invalid" : ""} ${className}`} {...rest} />
  );
}

/** Password field with a show/hide toggle. Only changes the input's `type`; the value and validation are untouched. */
export function PasswordInput({ id, value, onChange, autoComplete, error }) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="np-auth-input-wrap">
      <AuthInput id={id} type={visible ? "text" : "password"} autoComplete={autoComplete} value={value} onChange={onChange}
        error={error} className="np-auth-input-has-toggle" />
      <button type="button" onClick={() => setVisible((v) => !v)} aria-label={visible ? "Hide password" : "Show password"}
        aria-pressed={visible} aria-controls={id} className="np-auth-toggle">
        {visible ? <EyeOff className="h-[18px] w-[18px]" /> : <Eye className="h-[18px] w-[18px]" />}
      </button>
    </div>
  );
}

export function AuthButton({ loading, children, ...rest }) {
  return (
    <button type="submit" className="np-auth-button" disabled={loading} aria-busy={loading || undefined} {...rest}>
      {loading && <Loader2 className="np-auth-spinner" aria-hidden="true" />}
      {children}
    </button>
  );
}

export default function Login({ adminOnly = false }) {
  const { login, logout, expired, setExpired } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [form, setForm] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!form.email || !form.password) return setError("Enter your email and password.");
    setLoading(true);
    try {
      const authenticatedUser = await login(form.email, form.password);
      if (adminOnly && authenticatedUser?.role !== "ADMIN") {
        try { await logout(); } catch { /* The demo session may be unavailable if local demo mode is disabled. */ }
        setError("This account does not have administrator access.");
        return;
      }
      setExpired(false);
      navigate(location.state?.from || "/", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthShell title={adminOnly ? "Administrator sign in" : "Sign in"} subtitle={adminOnly ? "Use an authorized administrator account." : "Welcome back. Sign in to your NextPay workspace."}
      footer={adminOnly ? <>Return to the <Link to="/">demo dashboard</Link></> : <>No account? <Link to="/register">Create one</Link></>}>
      <form onSubmit={submit} className="np-auth-form" noValidate>
        {expired && <AuthAlert tone="info">Your session expired. Please sign in again.</AuthAlert>}
        {error && <AuthAlert>{error}</AuthAlert>}
        <AuthField label="Email" htmlFor="email">
          <AuthInput id="email" type="email" autoComplete="email" placeholder="you@example.com" value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </AuthField>
        <AuthField label="Password" htmlFor="password">
          <PasswordInput id="password" autoComplete="current-password" value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </AuthField>
        <AuthButton loading={loading}>Sign in</AuthButton>
      </form>
    </AuthShell>
  );
}
