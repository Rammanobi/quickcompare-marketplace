"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, OrderOut, Page } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { dateTime, errMsg, money } from "@/lib/format";
import { Card, EmptyState, ErrorBox, Loading, PageTitle, Pagination, StatusBadge } from "@/components/ui";

export default function OrdersPage() {
  const { allowed } = useRequireRole("customer");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<OrderOut> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!allowed) return;
    api.orders(page).then(setData).catch((e) => setError(errMsg(e)));
  }, [allowed, page]);

  if (!allowed) return <Loading />;
  return (
    <div>
      <PageTitle>My orders</PageTitle>
      {error && <ErrorBox message={error} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState icon="📦" title="No orders yet" action={<Link href="/shop" className="text-primary">Start shopping</Link>} />}
      {data && data.items.length > 0 && (
        <>
          <div className="space-y-3">
            {data.items.map((o) => (
              <Link key={o.id} href={`/orders/${o.id}`} className="block">
                <Card className="flex flex-wrap items-center justify-between gap-3 p-4 hover:border-primary">
                  <div>
                    <p className="font-semibold">Order #{o.id}</p>
                    <p className="text-xs text-gray-500">{dateTime(o.created_at)} · {o.vendor_orders.length} vendor{o.vendor_orders.length !== 1 ? "s" : ""}</p>
                  </div>
                  <StatusBadge status={o.status} />
                  <p className="font-bold">{money(o.grand_total)}</p>
                </Card>
              </Link>
            ))}
          </div>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={(p) => { setData(null); setPage(p); }} />
        </>
      )}
    </div>
  );
}
