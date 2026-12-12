"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ProductOut } from "@/lib/api";
import { errMsg, money } from "@/lib/format";
import { useAddToCart } from "@/lib/useAddToCart";
import { Badge, Button, Card, EmptyState, ErrorBox, Loading, ProductImage } from "@/components/ui";

export default function ProductPage() {
  const { slug } = useParams<{ slug: string }>();
  const [p, setP] = useState<ProductOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [qty, setQty] = useState(1);
  const { add, busy } = useAddToCart();

  useEffect(() => {
    api.product(slug).then(setP).catch((e) => (e?.status === 404 ? setNotFound(true) : setError(errMsg(e))));
  }, [slug]);

  if (notFound) return <EmptyState icon="🤷" title="Product not found" action={<Link href="/shop" className="text-primary">Back to shop</Link>} />;
  if (error) return <ErrorBox message={error} />;
  if (!p) return <Loading />;
  const max = Math.min(50, p.stock);

  return (
    <div>
      <Link href="/shop" className="mb-4 inline-block text-sm text-primary">← Back to shop</Link>
      <Card className="grid gap-6 p-4 md:grid-cols-2 md:p-6">
        <ProductImage name={p.name} src={p.image_url} internal className="h-64 w-full rounded-lg text-6xl md:h-80" />
        <div>
          <p className="text-sm text-gray-500">{p.category.name}</p>
          <h1 className="text-2xl font-bold">{p.name}</h1>
          <p className="text-sm text-gray-500">{[p.brand, p.unit_label].filter(Boolean).join(" · ")}</p>
          <p className="mt-1 text-sm">Sold by <span className="font-medium">{p.vendor.business_name}</span></p>
          <div className="mt-4 flex flex-wrap items-baseline gap-3">
            <span className="text-3xl font-extrabold">{money(p.price)}</span>
            {Number(p.mrp) > Number(p.price) && <span className="text-gray-500 line-through">{money(p.mrp)}</span>}
            {p.discount_pct > 0 && <Badge tone="green">{p.discount_pct}% off</Badge>}
          </div>
          <div className="mt-2">
            {p.in_stock ? (
              <Badge tone={p.stock <= 5 ? "amber" : "green"}>{p.stock <= 5 ? `Only ${p.stock} left` : `In stock (${p.stock})`}</Badge>
            ) : (
              <Badge tone="red">Out of stock</Badge>
            )}
          </div>
          {p.description && <p className="mt-4 whitespace-pre-line text-sm text-gray-700">{p.description}</p>}
          {p.in_stock && (
            <div className="mt-6 flex items-center gap-3">
              <div className="flex items-center rounded-lg border border-gray-300">
                <button className="px-3 py-2 disabled:opacity-40" aria-label="Decrease quantity" disabled={qty <= 1} onClick={() => setQty(qty - 1)}>−</button>
                <span className="w-8 text-center text-sm" aria-live="polite">{qty}</span>
                <button className="px-3 py-2 disabled:opacity-40" aria-label="Increase quantity" disabled={qty >= max} onClick={() => setQty(qty + 1)}>+</button>
              </div>
              <Button loading={busy === p.id} onClick={() => add(p.id, qty, p.name)}>Add to cart</Button>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
