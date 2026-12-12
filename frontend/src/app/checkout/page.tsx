"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, CartItem } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { useCart } from "@/lib/cart";
import { errMsg, money } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Loading, PageTitle, Textarea } from "@/components/ui";

export default function CheckoutPage() {
  const { allowed } = useRequireRole("customer");
  const { cart, setCart, refresh, error: cartError } = useCart();
  const router = useRouter();
  const [address, setAddress] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);

  if (!allowed) return <Loading />;
  if (!cart && cartError) return <ErrorBox message={cartError} onRetry={() => void refresh()} />;
  if (!cart) return <Loading />;
  if (cart.items.length === 0) {
    return <EmptyState title="Your cart is empty" action={<Link href="/shop" className="text-primary">Browse shop</Link>} />;
  }

  const addrErr =
    (touched || address.length > 0) && address.trim().length < 10
      ? address.trim().length === 0
        ? "Shipping address is required"
        : "Please enter a full address (at least 10 characters)"
      : undefined;
  const groups = new Map<number, { name: string; items: CartItem[] }>();
  for (const it of cart.items) {
    const g = groups.get(it.product.vendor.id) ?? { name: it.product.vendor.business_name, items: [] };
    g.items.push(it);
    groups.set(it.product.vendor.id, g);
  }

  async function place() {
    setTouched(true);
    if (address.trim().length < 10) return;
    setBusy(true);
    setError(null);
    try {
      const order = await api.checkout(address.trim());
      setCart(null);
      void refresh();
      router.push(`/orders/${order.id}`);
    } catch (e) {
      if (e instanceof ApiError) {
        setError({ code: e.code, message: e.message });
        if (e.code === "OUT_OF_STOCK" || e.code === "PRODUCT_UNAVAILABLE") void refresh();
      } else setError({ code: "ERR", message: errMsg(e) });
    } finally {
      setBusy(false);
    }
  }

  const stockIssue = error && (error.code === "OUT_OF_STOCK" || error.code === "PRODUCT_UNAVAILABLE");

  return (
    <div>
      <PageTitle>Checkout</PageTitle>
      {error && (
        <div className="mb-4">
          <ErrorBox message={stockIssue ? `${error.message}. Please adjust the quantity or remove the item in your cart, then try again.` : error.message} />
          {stockIssue && <Link href="/cart" className="mt-2 inline-block text-sm font-medium text-primary">Review cart →</Link>}
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-4">
          <Card className="p-4">
            <Textarea label="Shipping address" rows={4} required placeholder="House no, street, area, city, pincode" value={address} error={addrErr} onBlur={() => setTouched(true)} onChange={(e) => setAddress(e.target.value)} />
          </Card>
          <Card className="p-4">
            <h2 className="mb-2 text-sm font-semibold">Payment method</h2>
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" checked readOnly className="accent-primary" /> Mock payment (test mode)
            </label>
            <p className="mt-1 text-xs text-gray-500">No real money is charged.</p>
          </Card>
          {[...groups.entries()].map(([vid, g]) => (
            <Card key={vid}>
              <div className="border-b border-gray-100 px-4 py-2 text-sm font-semibold">Sold by {g.name}</div>
              <ul className="divide-y divide-gray-100 text-sm">
                {g.items.map((it) => (
                  <li key={it.id} className="flex justify-between gap-3 px-4 py-2">
                    <span>{it.product.name} × {it.qty}</span>
                    <span className="font-medium">{money(it.line_total)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          ))}
        </div>
        <Card className="h-fit p-4">
          <h2 className="mb-3 font-semibold">Summary</h2>
          <div className="flex justify-between text-sm"><span>Items ({cart.item_count})</span><span>{money(cart.items_total)}</span></div>
          <div className="mt-3 flex justify-between border-t border-gray-100 pt-3 font-bold"><span>Total</span><span>{money(cart.items_total)}</span></div>
          <Button className="mt-4 w-full" loading={busy} onClick={place}>Place order</Button>
        </Card>
      </div>
    </div>
  );
}
