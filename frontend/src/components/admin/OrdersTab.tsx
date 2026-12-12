"use client";

import { useCallback, useEffect, useState } from "react";
import { AdminOrder, api, Page } from "@/lib/api";
import { dateTime, errMsg, money } from "@/lib/format";
import { Card, EmptyState, ErrorBox, Loading, Pagination, Select, StatusBadge } from "@/components/ui";

export function AdminOrdersTab() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<AdminOrder> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.adminOrders({ status, page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [status, page]);
  useEffect(() => { load(); }, [load]);

  return (
    <div>
      <div className="mb-4 max-w-xs">
        <Select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option>
          {["placed", "partially_shipped", "completed", "cancelled"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
        </Select>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState title="No orders" />}
      <div className="space-y-3">
        {data?.items.map((o) => (
          <Card key={o.id} className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-semibold">Order #{o.id} <StatusBadge status={o.status} /></p>
                <p className="text-xs text-gray-500">{o.customer_email} · {dateTime(o.created_at)}</p>
              </div>
              <p className="font-bold">{money(o.grand_total)}</p>
            </div>
            <ul className="mt-3 space-y-2 text-sm">
              {o.vendor_orders.map((vo) => (
                <li key={vo.id} className="rounded-lg bg-gray-50 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{vo.vendor.business_name} <StatusBadge status={vo.status} /></span>
                    <span className="text-xs text-gray-600">Subtotal {money(vo.subtotal)} · Commission {money(vo.commission_total)} · GST {money(vo.gst_on_commission)} · Payout {money(vo.payout_amount)}</span>
                  </div>
                  <p className="mt-1 text-xs text-gray-500">{vo.items.map((i) => `${i.product_name} × ${i.qty}`).join(", ")}</p>
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}
    </div>
  );
}
