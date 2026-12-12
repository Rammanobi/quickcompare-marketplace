"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Page, ProductOut } from "@/lib/api";
import { errMsg, money } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Input, Loading, Modal, Pagination, Table, Td, Th, Toggle, useToast } from "@/components/ui";

export function AdminProductsTab() {
  const toast = useToast();
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<ProductOut> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<ProductOut | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const t = setTimeout(() => { setQ(input.trim()); setPage(1); }, 350);
    return () => clearTimeout(t);
  }, [input]);

  const load = useCallback(() => {
    api.adminProducts({ q, page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [q, page]);
  useEffect(() => { load(); }, [load]);

  async function setActive(p: ProductOut, v: boolean) {
    try {
      const u = await api.adminSetProductActive(p.id, v);
      setData((d) => (d ? { ...d, items: d.items.map((x) => (x.id === p.id ? u : x)) } : d));
    } catch (e) { toast(errMsg(e), "error"); }
  }
  async function confirmDelete() {
    if (!deleting) return;
    setBusy(true);
    try { await api.adminDeleteProduct(deleting.id); toast("Product deleted", "success"); setDeleting(null); load(); }
    catch (e) { toast(errMsg(e), "error"); }
    finally { setBusy(false); }
  }

  return (
    <div>
      <div className="mb-4 max-w-sm"><Input aria-label="Search products" type="search" placeholder="Search all products…" value={input} onChange={(e) => setInput(e.target.value)} /></div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState title="No products" />}
      {data && data.items.length > 0 && (
        <Card>
          <Table>
            <thead className="bg-gray-50"><tr><Th>Product</Th><Th>Vendor</Th><Th>Price</Th><Th>Stock</Th><Th>Active</Th><Th /></tr></thead>
            <tbody>
              {data.items.map((p) => (
                <tr key={p.id} className="border-t border-gray-100">
                  <Td><div className="font-medium">{p.name}</div><div className="text-xs text-gray-500">{p.category.name}</div></Td>
                  <Td>{p.vendor.business_name}</Td>
                  <Td>{money(p.price)}</Td>
                  <Td>{p.stock}</Td>
                  <Td><Toggle checked={p.is_active} onChange={(v) => setActive(p, v)} label="" ariaLabel={`Active: ${p.name}`} /></Td>
                  <Td className="text-right"><Button size="sm" variant="danger" onClick={() => setDeleting(p)}>Delete</Button></Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}
      <Modal open={!!deleting} title="Delete product?" onClose={() => setDeleting(null)}>
        <p className="text-sm text-gray-600">Delete “{deleting?.name}” from {deleting?.vendor.business_name}?</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button>
          <Button variant="danger" loading={busy} onClick={confirmDelete}>Delete</Button>
        </div>
      </Modal>
    </div>
  );
}
