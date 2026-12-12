"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { errMsg } from "@/lib/format";
import { fieldErrors } from "@/components/AuthForm";
import { Button, Card, ErrorBox, Input, PageTitle } from "@/components/ui";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [f, setF] = useState({ full_name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [fe, setFe] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!f.full_name.trim()) errs.full_name = "Name is required";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) errs.email = "Enter a valid email address";
    if (f.password.length < 8) errs.password = "Password must be at least 8 characters";
    setFe(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    setError(null);
    try {
      await register({ ...f, email: f.email.trim(), full_name: f.full_name.trim() });
      router.push("/");
    } catch (err) {
      setError(errMsg(err));
      if (err instanceof ApiError) setFe(fieldErrors(err.details));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageTitle>Create your account</PageTitle>
      <Card className="p-5">
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <ErrorBox message={error} />}
          <Input label="Full name" required value={f.full_name} error={fe.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
          <Input label="Email" type="email" required value={f.email} error={fe.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <Input label="Password" type="password" required hint="Minimum 8 characters" value={f.password} error={fe.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          <Button type="submit" loading={busy} className="w-full">Sign up</Button>
        </form>
        <p className="mt-4 text-sm text-gray-600">
          Already registered? <Link className="font-medium text-primary" href="/login">Log in</Link> ·{" "}
          <Link className="font-medium text-primary" href="/vendor/register">Register as a vendor</Link>
        </p>
      </Card>
    </div>
  );
}
