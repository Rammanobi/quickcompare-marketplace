"use client";

import { useState } from "react";
import { useRequireRole } from "@/lib/auth";
import { Loading, PageTitle, Tabs } from "@/components/ui";
import { VendorsTab } from "@/components/admin/VendorsTab";
import { CategoriesTab } from "@/components/admin/CategoriesTab";
import { AdminProductsTab } from "@/components/admin/ProductsTab";
import { AdminOrdersTab } from "@/components/admin/OrdersTab";
import { SettlementsTab } from "@/components/admin/SettlementsTab";
import { DataHealthTab } from "@/components/admin/DataHealthTab";

type Tab = "vendors" | "categories" | "products" | "orders" | "settlements" | "health";

export default function AdminPage() {
  const { allowed } = useRequireRole("admin");
  const [tab, setTab] = useState<Tab>("vendors");
  if (!allowed) return <Loading />;
  return (
    <div>
      <PageTitle>Admin</PageTitle>
      <Tabs<Tab>
        tabs={[
          { id: "vendors", label: "Vendors" },
          { id: "categories", label: "Categories" },
          { id: "products", label: "Products" },
          { id: "orders", label: "Orders" },
          { id: "settlements", label: "Settlements" },
          { id: "health", label: "Data health" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "vendors" && <VendorsTab />}
      {tab === "categories" && <CategoriesTab />}
      {tab === "products" && <AdminProductsTab />}
      {tab === "orders" && <AdminOrdersTab />}
      {tab === "settlements" && <SettlementsTab />}
      {tab === "health" && <DataHealthTab />}
    </div>
  );
}
