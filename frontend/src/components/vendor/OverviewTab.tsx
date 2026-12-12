"use client";

import { useEffect, useState } from "react";
import { api, VendorSummary } from "@/lib/api";
import { errMsg, money } from "@/lib/format";
import { Card, ErrorBox, Loading } from "@/components/ui";

export function OverviewTab() {
  const [s, setS] = useState<VendorSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.vendorSummary().then(setS).catch((e) => setError(errMsg(e))); }, []);
  if (error) return <ErrorBox message={error} />;
  if (!s) return <Loading />;
  const tiles: [string, string, boolean?][] = [
    ["Gross sales", money(s.gross_sales)],
    ["Commission", money(s.commission)],
    ["GST on commission", money(s.gst_on_commission)],
    ["Payout due", money(s.payout_due), true],
    ["Payout settled", money(s.payout_settled)],
    ["Orders", String(s.orders_count)],
    ["Products", String(s.products_count)],
    ["Low stock", String(s.low_stock_count)],
  ];
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {tiles.map(([label, val, hl]) => (
        <Card key={label} className={`p-4 ${hl ? "border-primary bg-emerald-50" : ""}`}>
          <p className="text-xs text-gray-500">{label}</p>
          <p className="mt-1 text-xl font-bold">{val}</p>
        </Card>
      ))}
    </div>
  );
}
