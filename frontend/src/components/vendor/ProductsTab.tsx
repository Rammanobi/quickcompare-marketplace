"use client";

import { useCallback, useEffect, useState } from "react";
import { api, CategoryOut, Page, ProductOut } from "@/lib/api";
import { errMsg, money } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorBox, Input, Loading, Modal, Pagination, Table, Td, Th, Toggle, useToast } from "@/components/ui";
import { ProductForm } from "./ProductForm";

function StockCell({ p, onUpdated }: { p: ProductOut; onUpdated: (p: ProductOut) => void }) {
  const [v, setV] = useState(String(p.stock));
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const n = Number(v);
  const valid = v !== "" && Number.isInteger(n) && n >= 0;
  async function save() {
    setBusy(true);
    try {
      onUpdated(await api.vendorSetStock(p.id, n));
      toast("Stock updated", "success");
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex items-center gap-1">
      <input aria-label={`Stock for ${p.name}`} type="number" min={0} value={v} onChange={(e) => setV(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && valid && n !== p.stock && !busy) save(); }} className="w-16 rounded-md border border-gray-300 px-2 py-1 text-sm" />
      {valid && n !== p.stock && <Button size="sm" loading={busy} onClick={save}>Save</Button>}
    </div>
  );
}

export function ProductsTab() {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<ProductOut> | null>(null);
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<ProductOut | null | "new">(null);
  const [deleting, setDeleting] = useState<ProductOut | null>(null);
  const [delBusy, setDelBusy] = useState(false);

  const load = useCallback(() => {
    api.vendorProducts({ q, page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [q, page]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.categories().then(setCats).catch(() => {}); }, []);

  const replace = (p: ProductOut) => setData((d) => (d ? { ...d, items: d.items.map((x) => (x.id === p.id ? p : x)) } : d));

  async function toggleActive(p: ProductOut, v: boolean) {
    try { replace(await api.vendorUpdateProduct(p.id, { is_active: v })); } catch (e) { toast(errMsg(e), "error"); }
  }
  async function confirmDelete() {
    if (!deleting) return;
    setDelBusy(true);
    try {
      await api.vendorDeleteProduct(deleting.id);
      toast("Product deleted", "success");
      setDeleting(null);
      load();
    } catch (e) {
      toast(errMsg(e), "error");
    } finally {
      setDelBusy(false);
    }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="min-w-[12rem] flex-1"><Input aria-label="Search your products" type="search" placeholder="Search your products…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} /></div>
        <Button onClick={() => setEditing("new")}>+ New product</Button>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState icon="📦" title="No products yet" hint="Create your first product to start selling." />}
      {data && data.items.length > 0 && (
        <Card>
          <Table>
            <thead className="bg-gray-50"><tr><Th>Product</Th><Th>Category</Th><Th>Price</Th><Th>Stock</Th><Th>Active</Th><Th /></tr></thead>
            <tbody>
              {data.items.map((p) => (
                <tr key={p.id} className="border-t border-gray-100">
                  <Td><div className="font-medium">{p.name}</div><div className="text-xs text-gray-500">{[p.brand, p.unit_label].filter(Boolean).join(" · ")}</div></Td>
                  <Td>{p.category.name}</Td>
                  <Td className="whitespace-nowrap">{money(p.price)} <span className="text-xs text-gray-500 line-through">{money(p.mrp)}</span></Td>
                  <Td><StockCell key={p.stock} p={p} onUpdated={replace} />{p.stock <= 5 && <Badge tone="amber" className="mt-1">Low</Badge>}</Td>
                  <Td><Toggle checked={p.is_active} onChange={(v) => toggleActive(p, v)} label="" ariaLabel={`Active: ${p.name}`} /></Td>
                  <Td className="whitespace-nowrap text-right">
                    <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>Edit</Button>{" "}
                    <Button size="sm" variant="danger" onClick={() => setDeleting(p)}>Delete</Button>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}

      <Modal open={editing !== null} title={editing === "new" ? "New product" : "Edit product"} onClose={() => setEditing(null)}>
        {editing !== null && (
          <ProductForm
            product={editing === "new" ? null : editing}
            categories={cats}
            onCancel={() => setEditing(null)}
            onSaved={() => { toast("Product saved", "success"); setEditing(null); load(); }}
          />
        )}
      </Modal>
      <Modal open={!!deleting} title="Delete product?" onClose={() => setDeleting(null)}>
        <p className="text-sm text-gray-600">“{deleting?.name}” will be removed from the shop. This cannot be undone.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button>
          <Button variant="danger" loading={delBusy} onClick={confirmDelete}>Delete</Button>
        </div>
      </Modal>
    </div>
  );
}
