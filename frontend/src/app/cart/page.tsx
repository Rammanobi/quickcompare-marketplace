"use client";

import Link from "next/link";
import { useState } from "react";
import { api, CartItem } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { useCart } from "@/lib/cart";
import { errMsg, money } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Loading, PageTitle, ProductImage, useToast } from "@/components/ui";

export default function CartPage() {
  const { allowed } = useRequireRole("customer");
  const { cart, setCart, error, refresh } = useCart();
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);

  if (!allowed) return <Loading />;
  if (!cart && error) return <ErrorBox message={error} onRetry={() => void refresh()} />;
  if (!cart) return <Loading label="Loading cart…" />;

  async function run(id: number, fn: () => Promise<typeof cart>) {
    setBusy(id);
    try {
      setCart(await fn());
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setBusy(null);
    }
  }

  const groups = new Map<number, { name: string; items: CartItem[] }>();
  for (const it of cart.items) {
    const g = groups.get(it.product.vendor.id) ?? { name: it.product.vendor.business_name, items: [] };
    g.items.push(it);
    groups.set(it.product.vendor.id, g);
  }

  return (
    <div>
      <PageTitle>Your cart</PageTitle>
      {cart.items.length === 0 ? (
        <EmptyState title="Your cart is empty" hint="Add some groceries from the shop." action={<Link href="/shop" className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white">Browse shop</Link>} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="space-y-4">
            {[...groups.entries()].map(([vid, g]) => (
              <Card key={vid}>
                <div className="border-b border-gray-100 px-4 py-2 text-sm font-semibold">Sold by {g.name}</div>
                <ul className="divide-y divide-gray-100">
                  {g.items.map((it) => (
                    <li key={it.id} className="flex flex-wrap items-center gap-3 p-4">
                      <ProductImage name={it.product.name} src={it.product.image_url} internal className="h-14 w-14 shrink-0 rounded-lg text-lg" />
                      <div className="min-w-[8rem] flex-1">
                        <Link href={`/shop/${it.product.slug}`} className="font-medium hover:text-primary">{it.product.name}</Link>
                        <p className="text-sm text-gray-500">{money(it.product.price)} each</p>
                        {!it.product.in_stock && <p className="text-xs text-red-600">Out of stock</p>}
                      </div>
                      <div className="flex items-center rounded-lg border border-gray-300">
                        <button aria-label="Decrease quantity" className="px-2.5 py-1 disabled:opacity-40" disabled={busy === it.id || it.qty <= 1} onClick={() => run(it.id, () => api.updateCartItem(it.id, it.qty - 1))}>−</button>
                        <span className="w-8 text-center text-sm">{it.qty}</span>
                        <button aria-label="Increase quantity" className="px-2.5 py-1 disabled:opacity-40" disabled={busy === it.id || it.qty >= 50} onClick={() => run(it.id, () => api.updateCartItem(it.id, it.qty + 1))}>+</button>
                      </div>
                      <div className="w-20 text-right font-semibold">{money(it.line_total)}</div>
                      <Button size="sm" variant="ghost" disabled={busy === it.id} onClick={() => run(it.id, () => api.removeCartItem(it.id))}>Remove</Button>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
          <Card className="h-fit p-4">
            <h2 className="mb-3 font-semibold">Order summary</h2>
            <div className="flex justify-between text-sm"><span>Items ({cart.item_count})</span><span>{money(cart.items_total)}</span></div>
            <div className="mt-1 flex justify-between text-sm text-gray-500"><span>Delivery</span><span>Free</span></div>
            <div className="mt-3 flex justify-between border-t border-gray-100 pt-3 font-bold"><span>Total</span><span>{money(cart.items_total)}</span></div>
            <Link href="/checkout" className="mt-4 block rounded-lg bg-primary px-4 py-2.5 text-center text-sm font-medium text-white hover:bg-primary-dark">Proceed to checkout</Link>
          </Card>
        </div>
      )}
    </div>
  );
}
