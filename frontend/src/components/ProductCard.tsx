"use client";

import Link from "next/link";
import { ProductOut } from "@/lib/api";
import { money } from "@/lib/format";
import { useAddToCart } from "@/lib/useAddToCart";
import { Badge, Button, Card, ProductImage } from "./ui";

export function ProductCard({ p }: { p: ProductOut }) {
  const { add, busy } = useAddToCart();
  return (
    <Card className="flex flex-col overflow-hidden">
      <Link href={`/shop/${p.slug}`}>
        <ProductImage name={p.name} src={p.image_url} internal className="h-36 w-full text-3xl" />
      </Link>
      <div className="flex flex-1 flex-col p-3">
        <Link href={`/shop/${p.slug}`} className="font-medium leading-snug hover:text-primary">{p.name}</Link>
        <p className="text-xs text-gray-500">{[p.brand, p.unit_label].filter(Boolean).join(" · ")}</p>
        <p className="mt-0.5 text-xs text-gray-500">Sold by {p.vendor.business_name}</p>
        <div className="mt-2 flex flex-wrap items-baseline gap-x-2">
          <span className="text-lg font-bold">{money(p.price)}</span>
          {Number(p.mrp) > Number(p.price) && <span className="text-xs text-gray-500 line-through">{money(p.mrp)}</span>}
          {p.discount_pct > 0 && <Badge tone="green">{p.discount_pct}% off</Badge>}
        </div>
        <div className="mt-auto pt-3">
          {p.in_stock ? (
            <Button size="sm" className="w-full" loading={busy === p.id} onClick={() => add(p.id, 1, p.name)}>
              Add to cart
            </Button>
          ) : (
            <Button size="sm" variant="secondary" className="w-full" disabled>Out of stock</Button>
          )}
        </div>
      </div>
    </Card>
  );
}
