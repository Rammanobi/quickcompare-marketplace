"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "@/lib/auth";
import { useCart } from "@/lib/cart";
import { Button, cx } from "./ui";

export function Header() {
  const { user, logout } = useAuth();
  const { count } = useCart();
  const path = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  const links: { href: string; label: string; badge?: number }[] = [
    { href: "/", label: "Compare" },
    { href: "/shop", label: "Shop" },
  ];
  // Cart and orders are customer-only on the API (403 for vendor/admin), so hide them there.
  if (!user || user.role === "customer") {
    links.push({ href: "/cart", label: "Cart", badge: count }, { href: "/orders", label: "My orders" });
  }
  if (user?.role === "vendor") links.push({ href: "/vendor", label: "Vendor dashboard" });
  if (user?.role === "admin") links.push({ href: "/admin", label: "Admin" });

  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));

  return (
    <header className="sticky top-0 z-40 border-b border-gray-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
        <Link href="/" className="text-xl font-extrabold tracking-tight text-primary">
          QuickCompare
        </Link>
        <nav className="ml-4 hidden items-center gap-1 md:flex">
          {links.map((l) => (
            <Link key={l.href} href={l.href} className={cx("rounded-md px-3 py-1.5 text-sm font-medium", active(l.href) ? "bg-emerald-50 text-primary" : "text-gray-600 hover:text-ink")}>
              {l.label}
              {!!l.badge && <span data-testid="cart-count" className="ml-1.5 rounded-full bg-primary px-1.5 py-0.5 text-[10px] text-white">{l.badge}</span>}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          {user ? (
            <>
              <span className="hidden text-sm text-gray-600 lg:inline">{user.full_name}</span>
              <Button size="sm" variant="secondary" onClick={() => { logout(); router.push("/"); }}>
                Logout
              </Button>
            </>
          ) : (
            <>
              <Link href="/login" className="rounded-lg px-3 py-1.5 text-sm font-medium hover:bg-gray-100">Login</Link>
              <Link href="/register" className="hidden rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-white hover:bg-primary-dark sm:inline">Sign up</Link>
            </>
          )}
          <button className="rounded-md p-2 hover:bg-gray-100 md:hidden" aria-label="Toggle menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            <span className="block h-0.5 w-5 bg-ink" />
            <span className="mt-1 block h-0.5 w-5 bg-ink" />
            <span className="mt-1 block h-0.5 w-5 bg-ink" />
          </button>
        </div>
      </div>
      {open && (
        <nav className="flex flex-col border-t border-gray-100 px-4 py-2 md:hidden">
          {links.map((l) => (
            <Link key={l.href} href={l.href} onClick={() => setOpen(false)} className={cx("rounded-md px-2 py-2 text-sm font-medium", active(l.href) ? "text-primary" : "text-gray-700")}>
              {l.label}
              {!!l.badge && <span className="ml-1.5 rounded-full bg-primary px-1.5 py-0.5 text-[10px] text-white">{l.badge}</span>}
            </Link>
          ))}
          {!user && <Link href="/register" onClick={() => setOpen(false)} className="px-2 py-2 text-sm font-medium text-primary">Sign up</Link>}
        </nav>
      )}
    </header>
  );
}
