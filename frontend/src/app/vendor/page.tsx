"use client";

import { useEffect, useState } from "react";
import { api, VendorOut } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { errMsg } from "@/lib/format";
import { Card, ErrorBox, Loading, PageTitle, StatusBadge, Tabs } from "@/components/ui";
import { OverviewTab } from "@/components/vendor/OverviewTab";
import { ProductsTab } from "@/components/vendor/ProductsTab";
import { OrdersTab } from "@/components/vendor/OrdersTab";

type Tab = "overview" | "products" | "orders";

export default function VendorDashboard() {
  const { allowed } = useRequireRole("vendor");
  const [vendor, setVendor] = useState<VendorOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");

  useEffect(() => {
    if (allowed) api.vendorMe().then(setVendor).catch((e) => setError(errMsg(e)));
  }, [allowed]);

  if (!allowed) return <Loading />;
  if (error) return <ErrorBox message={error} />;
  if (!vendor) return <Loading />;

  if (vendor.status !== "approved") {
    const rejected = vendor.status === "rejected";
    return (
      <div className="mx-auto max-w-lg">
        <Card className="p-6 text-center">
          <div className="text-3xl" aria-hidden>{rejected ? "🚫" : "⏳"}</div>
          <h1 className="mt-2 text-xl font-bold">{vendor.business_name}</h1>
          <p className="mt-2"><StatusBadge status={vendor.status} /></p>
          <p className="mt-3 text-sm text-gray-600">
            {rejected ? "Your vendor application was rejected." : "Your account is pending approval by an admin. You'll be able to list products once approved."}
          </p>
          {rejected && vendor.rejection_reason && (
            <p className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800"><strong>Reason:</strong> {vendor.rejection_reason}</p>
          )}
        </Card>
      </div>
    );
  }

  return (
    <div>
      <PageTitle sub={vendor.business_name}>Vendor dashboard</PageTitle>
      <Tabs<Tab> tabs={[{ id: "overview", label: "Overview" }, { id: "products", label: "Products" }, { id: "orders", label: "Orders" }]} value={tab} onChange={setTab} />
      {tab === "overview" && <OverviewTab />}
      {tab === "products" && <ProductsTab />}
      {tab === "orders" && <OrdersTab />}
    </div>
  );
}
