"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Page, SubOrderStatus, VendorOrderListItem } from "@/lib/api";
import { dateTime, errMsg, money } from "@/lib/format";
import { Card, EmptyState, ErrorBox, Loading, Pagination, Select, StatusBadge, useToast } from "@/components/ui";

const NEXT: Record<SubOrderStatus, SubOrderStatus[]> = {
  pending: ["accepted", "cancelled"],
  accepted: ["shipped", "cancelled"],
  shipped: ["delivered"],
  delivered: [],
  cancelled: [],
};

export function OrdersTab() {
  const toast = useToast();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<VendorOrderListItem> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    api.vendorOrders({ status, page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [status, page]);
  useEffect(() => { load(); }, [load]);

  async function change(o: VendorOrderListItem, next: string) {
    if (!next) return;
    setBusy(o.id);
    try {
      const upd = await api.vendorSetOrderStatus(o.id, next);
      setData((d) => (d ? { ...d, items: d.items.map((x) => (x.id === o.id ? { ...x, ...upd } : x)) } : d));
      toast(`Order #${o.order_id} marked ${next}`, "success");
    } catch (e) {
      toast(errMsg(e), "error");
      load();
    } finally {
      setBusy(null);
    }
  }

  return (
    <div>
      <div className="mb-4 max-w-xs">
        <Select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option>
          {Object.keys(NEXT).map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState icon="🧾" title="No orders" hint="Orders for your products will show up here." />}
      <div className="space-y-3">
        {data?.items.map((o) => {
          const next = NEXT[o.status] ?? [];
          return (
            <Card key={o.id} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-semibold">Order #{o.order_id} <StatusBadge status={o.status} /></p>
                  <p className="text-xs text-gray-500">{dateTime(o.created_at)} · {o.customer_name}</p>
                  <p className="mt-1 max-w-md whitespace-pre-line text-xs text-gray-600">{o.shipping_address}</p>
                </div>
                <div className="w-40">
                  {next.length > 0 ? (
                    <Select aria-label={`Update status of order ${o.order_id}`} value="" disabled={busy === o.id} onChange={(e) => change(o, e.target.value)}>
                      <option value="">Update status…</option>
                      {next.map((s) => <option key={s} value={s}>{s}</option>)}
                    </Select>
                  ) : <p className="text-xs text-gray-500">No further actions</p>}
                </div>
              </div>
              <ul className="mt-3 divide-y divide-gray-100 text-sm">
                {o.items.map((it) => (
                  <li key={it.id} className="flex justify-between py-1.5"><span>{it.product_name} × {it.qty}</span><span>{money(it.line_total)}</span></li>
                ))}
              </ul>
              <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-gray-100 pt-3 text-xs sm:grid-cols-4">
                <div><dt className="text-gray-500">Subtotal</dt><dd className="font-semibold">{money(o.subtotal)}</dd></div>
                <div><dt className="text-gray-500">Commission + GST</dt><dd className="font-semibold">{money(o.commission_total)} + {money(o.gst_on_commission)}</dd></div>
                <div><dt className="text-gray-500">Your payout</dt><dd className="font-semibold text-primary-dark">{money(o.payout_amount)}</dd></div>
                <div><dt className="text-gray-500">Settlement</dt><dd><StatusBadge status={o.settlement_status} /></dd></div>
              </dl>
            </Card>
          );
        })}
      </div>
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}
    </div>
  );
}
