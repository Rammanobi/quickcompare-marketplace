"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { errMsg } from "@/lib/format";
import { fieldErrors } from "@/components/AuthForm";
import { Button, Card, ErrorBox, Input, PageTitle } from "@/components/ui";

export default function VendorRegisterPage() {
  const { registerVendor } = useAuth();
  const [f, setF] = useState({ full_name: "", email: "", password: "", business_name: "", phone: "", gstin: "" });
  const [error, setError] = useState<string | null>(null);
  const [fe, setFe] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (!f.full_name.trim()) errs.full_name = "Name is required";
    if (!f.business_name.trim()) errs.business_name = "Business name is required";
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(f.email.trim())) errs.email = "Enter a valid email address";
    if (f.password.length < 8) errs.password = "Password must be at least 8 characters";
    setFe(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    setError(null);
    try {
      await registerVendor({
        full_name: f.full_name.trim(),
        email: f.email.trim(),
        password: f.password,
        business_name: f.business_name.trim(),
        ...(f.phone.trim() ? { phone: f.phone.trim() } : {}),
        ...(f.gstin.trim() ? { gstin: f.gstin.trim().toUpperCase() } : {}),
      });
      setDone(true);
    } catch (err) {
      setError(errMsg(err));
      if (err instanceof ApiError) setFe(fieldErrors(err.details));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <div className="mx-auto max-w-md">
        <Card className="p-6 text-center">
          <div className="text-3xl" aria-hidden>⏳</div>
          <h1 className="mt-2 text-xl font-bold">Pending approval</h1>
          <p className="mt-2 text-sm text-gray-600">
            Thanks for registering <strong>{f.business_name}</strong>. An admin needs to approve your vendor account before you can list products. You can check your status on the dashboard.
          </p>
          <Link href="/vendor" className="mt-4 inline-block rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white hover:bg-primary-dark">
            Go to vendor dashboard
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md">
      <PageTitle sub="Your account will be reviewed by an admin before you can sell.">Become a vendor</PageTitle>
      <Card className="p-5">
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <ErrorBox message={error} />}
          <Input label="Your name" required value={f.full_name} error={fe.full_name} onChange={set("full_name")} />
          <Input label="Business name" required value={f.business_name} error={fe.business_name} onChange={set("business_name")} />
          <Input label="Email" type="email" required value={f.email} error={fe.email} onChange={set("email")} />
          <Input label="Password" type="password" required hint="Minimum 8 characters" value={f.password} error={fe.password} onChange={set("password")} />
          <Input label="Phone (optional)" type="tel" value={f.phone} error={fe.phone} onChange={set("phone")} />
          <Input label="GSTIN (optional)" value={f.gstin} error={fe.gstin} maxLength={15} onChange={set("gstin")} />
          <Button type="submit" loading={busy} className="w-full">Register as vendor</Button>
        </form>
        <p className="mt-4 text-sm text-gray-600">
          Just shopping? <Link className="font-medium text-primary" href="/register">Customer sign up</Link>
        </p>
      </Card>
    </div>
  );
}
