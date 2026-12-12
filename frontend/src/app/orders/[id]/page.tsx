"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, OrderOut } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { dateTime, errMsg, money } from "@/lib/format";
import { Card, ErrorBox, Loading, StatusBadge } from "@/components/ui";
import { StatusTimeline } from "@/components/StatusTimeline";

export default function OrderDetailPage() {
  const { allowed } = useRequireRole("customer");
  const { id } = useParams<{ id: string }>();
  const [o, setO] = useState<OrderOut | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed) return;
    api.order(id).then(setO).catch((e) => setError(errMsg(e)));
  }, [allowed, id]);

  if (!allowed) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  if (!o) return <Loading />;

  return (
    <div>
      <Link href="/orders" className="mb-3 inline-block text-sm text-primary">← All orders</Link>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold">Order #{o.id}</h1>
        <StatusBadge status={o.status} />
        <span className="text-sm text-gray-500">{dateTime(o.created_at)}</span>
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <div className="space-y-4">
          {o.vendor_orders.map((vo) => (
            <Card key={vo.id} className="p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="font-semibold">Sold by {vo.vendor.business_name}</h2>
                <StatusBadge status={vo.status} />
              </div>
              <StatusTimeline status={vo.status} />
              <ul className="mt-4 divide-y divide-gray-100 text-sm">
                {vo.items.map((it) => (
                  <li key={it.id} className="flex justify-between gap-3 py-2">
                    <span>{it.product_name} × {it.qty} <span className="text-gray-500">@ {money(it.unit_price)}</span></span>
                    <span className="font-medium">{money(it.line_total)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-right text-sm font-semibold">Subtotal {money(vo.subtotal)}</p>
            </Card>
          ))}
        </div>
        <div className="space-y-4">
          <Card className="p-4 text-sm">
            <h2 className="mb-2 font-semibold">Totals</h2>
            <div className="flex justify-between"><span>Items</span><span>{money(o.items_total)}</span></div>
            <div className="mt-2 flex justify-between border-t border-gray-100 pt-2 font-bold"><span>Grand total</span><span>{money(o.grand_total)}</span></div>
          </Card>
          <Card className="p-4 text-sm">
            <h2 className="mb-2 font-semibold">Shipping to</h2>
            <p className="whitespace-pre-line text-gray-700">{o.shipping_address}</p>
          </Card>
          {o.payment && (
            <Card className="p-4 text-sm">
              <h2 className="mb-2 font-semibold">Payment</h2>
              <p>{o.payment.provider} (test mode) <StatusBadge status={o.payment.status} /></p>
              <p className="mt-1 text-xs text-gray-500">Ref {o.payment.provider_ref}</p>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
