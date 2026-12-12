"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/lib/auth";
import { errMsg } from "@/lib/format";
import { Button, Card, ErrorBox, Input, PageTitle } from "@/components/ui";

const DEMO = [
  ["Customer", "customer@demo.local", "Customer@123"],
  ["Vendor", "freshmart@demo.local", "Vendor@123"],
  ["Admin", "admin@demo.local", "Admin@123"],
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const u = await login(email.trim(), password);
      router.push(u.role === "vendor" ? "/vendor" : u.role === "admin" ? "/admin" : "/");
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageTitle>Log in</PageTitle>
      <Card className="p-5">
        <form onSubmit={submit} className="space-y-4">
          {error && <ErrorBox message={error} />}
          <Input label="Email" type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <Input label="Password" type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <Button type="submit" loading={busy} className="w-full">Log in</Button>
        </form>
        <p className="mt-4 text-sm text-gray-600">
          New here? <Link className="font-medium text-primary" href="/register">Create an account</Link> ·{" "}
          <Link className="font-medium text-primary" href="/vendor/register">Sell on QuickCompare</Link>
        </p>
      </Card>
      <Card className="mt-4 p-4">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-gray-500">Demo accounts (click to fill)</p>
        <div className="flex flex-wrap gap-2">
          {DEMO.map(([label, em, pw]) => (
            <Button key={em} size="sm" variant="secondary" type="button" onClick={() => { setEmail(em); setPassword(pw); }}>
              {label}
            </Button>
          ))}
        </div>
      </Card>
    </div>
  );
}
