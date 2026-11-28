import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../services/api";
import { AuthAlert, AuthButton, AuthField, AuthInput, AuthShell, PasswordInput } from "./Login";

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ full_name: "", email: "", password: "", confirm: "" });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    const v = {};
    if (!form.full_name.trim()) v.full_name = "Required";
    if (!/^\S+@\S+\.\S+$/.test(form.email)) v.email = "Enter a valid email address";
    if (form.password.length < 8) v.password = "At least 8 characters";
    if (form.confirm !== form.password) v.confirm = "Passwords do not match";
    setErrors(v);
    if (Object.keys(v).length) return;
    setLoading(true);
    setError("");
    try {
      await register({ full_name: form.full_name.trim(), email: form.email, password: form.password });
      navigate("/", { replace: true });
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <AuthShell title="Create your account" subtitle="Your predictions are private to your account." footer={<>Already registered? <Link to="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="np-auth-form" noValidate>
        {error && <AuthAlert>{error}</AuthAlert>}
        <AuthField label="Full name" htmlFor="full_name" error={errors.full_name}>
          <AuthInput id="full_name" autoComplete="name" value={form.full_name} onChange={set("full_name")} error={errors.full_name} />
        </AuthField>
        <AuthField label="Email" htmlFor="email" error={errors.email}>
          <AuthInput id="email" type="email" autoComplete="email" placeholder="you@example.com" value={form.email} onChange={set("email")} error={errors.email} />
        </AuthField>
        <AuthField label="Password" htmlFor="password" error={errors.password} hint="At least 8 characters">
          <PasswordInput id="password" autoComplete="new-password" value={form.password} onChange={set("password")} error={errors.password} />
        </AuthField>
        <AuthField label="Confirm password" htmlFor="confirm" error={errors.confirm}>
          <PasswordInput id="confirm" autoComplete="new-password" value={form.confirm} onChange={set("confirm")} error={errors.confirm} />
        </AuthField>
        <AuthButton loading={loading}>Create account</AuthButton>
      </form>
    </AuthShell>
  );
}
