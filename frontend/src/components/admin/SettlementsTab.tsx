"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Settlement } from "@/lib/api";
import { errMsg, money } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Loading, Table, Td, Th, useToast } from "@/components/ui";

export function SettlementsTab() {
  const toast = useToast();
  const [rows, setRows] = useState<Settlement[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    api.adminSettlements().then((d) => { setRows(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, []);
  useEffect(() => { load(); }, [load]);

  async function pay(s: Settlement) {
    setBusy(s.vendor.id);
    try {
      const r = await api.adminMarkPaid(s.vendor.id);
      toast(`Settled ${r.settled_count} order(s) for ${s.vendor.business_name}: ${money(r.amount)}`, "success");
      load();
    } catch (e) { toast(errMsg(e), "error"); }
    finally { setBusy(null); }
  }

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!rows) return <Loading />;
  if (rows.length === 0) return <EmptyState title="No settlements yet" hint="Delivered orders become due for payout." />;
  return (
    <Card>
      <Table>
        <thead className="bg-gray-50"><tr><Th>Vendor</Th><Th>Orders</Th><Th>Gross</Th><Th>Commission</Th><Th>GST</Th><Th>Payout due</Th><Th>Settled</Th><Th /></tr></thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.vendor.id} className="border-t border-gray-100">
              <Td className="font-medium">{s.vendor.business_name}</Td>
              <Td>{s.orders}</Td>
              <Td>{money(s.gross_sales)}</Td>
              <Td>{money(s.commission)}</Td>
              <Td>{money(s.gst_on_commission)}</Td>
              <Td className="font-semibold text-primary-dark">{money(s.payout_due)}</Td>
              <Td>{money(s.payout_settled)}</Td>
              <Td className="text-right"><Button size="sm" loading={busy === s.vendor.id} disabled={Number(s.payout_due) <= 0} onClick={() => pay(s)}>Mark paid</Button></Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}
