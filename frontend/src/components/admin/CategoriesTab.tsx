"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError, CategoryOut } from "@/lib/api";
import { fieldErrors } from "@/components/AuthForm";
import { errMsg } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Input, Loading, Modal, Select, Table, Td, Th, useToast } from "@/components/ui";

export function CategoriesTab() {
  const toast = useToast();
  const [cats, setCats] = useState<CategoryOut[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<CategoryOut | "new" | null>(null);
  const [deleting, setDeleting] = useState<CategoryOut | null>(null);
  const [f, setF] = useState({ name: "", rate: "", parent: "" });
  const [fe, setFe] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.adminCategories().then((d) => { setCats(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, []);
  useEffect(() => { load(); }, [load]);

  function open(c: CategoryOut | "new") {
    setEditing(c);
    setFe({});
    setF(c === "new" ? { name: "", rate: "", parent: "" } : { name: c.name, rate: c.commission_rate, parent: c.parent_id ? String(c.parent_id) : "" });
  }

  async function save() {
    const e: Record<string, string> = {};
    const rate = Number(f.rate);
    if (!f.name.trim()) e.name = "Name is required";
    if (f.rate === "" || Number.isNaN(rate) || rate < 0 || rate > 50) e.rate = "Enter a commission rate between 0 and 50 (%)";
    setFe(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    try {
      if (editing === "new") {
        await api.adminCreateCategory({ name: f.name.trim(), commission_rate: f.rate, parent_id: f.parent ? Number(f.parent) : null });
      } else if (editing) {
        await api.adminUpdateCategory(editing.id, { name: f.name.trim(), commission_rate: f.rate });
      }
      toast("Category saved", "success");
      setEditing(null);
      load();
    } catch (err) {
      const fe2 = err instanceof ApiError ? fieldErrors(err.details) : {};
      if (fe2.commission_rate || fe2.name) setFe({ rate: fe2.commission_rate ?? "", name: fe2.name ?? "" });
      toast(errMsg(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    setBusy(true);
    try { await api.adminDeleteCategory(deleting.id); toast("Category deleted", "success"); setDeleting(null); load(); }
    catch (e) { toast(errMsg(e), "error"); setDeleting(null); }
    finally { setBusy(false); }
  }

  return (
    <div>
      <div className="mb-4 flex justify-between gap-3">
        <p className="text-sm text-gray-600">Commission rate is the marketplace share taken per item, as a percentage (0–50).</p>
        <Button onClick={() => open("new")}>+ New category</Button>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!cats && !error && <Loading />}
      {cats && cats.length === 0 && <EmptyState title="No categories" />}
      {cats && cats.length > 0 && (
        <Card>
          <Table>
            <thead className="bg-gray-50"><tr><Th>Name</Th><Th>Slug</Th><Th>Parent</Th><Th>Commission</Th><Th /></tr></thead>
            <tbody>
              {cats.map((c) => (
                <tr key={c.id} className="border-t border-gray-100">
                  <Td className="font-medium">{c.name}</Td>
                  <Td className="text-gray-500">{c.slug}</Td>
                  <Td>{cats.find((p) => p.id === c.parent_id)?.name ?? "—"}</Td>
                  <Td>{c.commission_rate}</Td>
                  <Td className="whitespace-nowrap text-right">
                    <Button size="sm" variant="secondary" onClick={() => open(c)}>Edit</Button>{" "}
                    <Button size="sm" variant="danger" onClick={() => setDeleting(c)}>Delete</Button>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      <Modal open={editing !== null} title={editing === "new" ? "New category" : "Edit category"} onClose={() => setEditing(null)}>
        <div className="space-y-3">
          <Input label="Name" value={f.name} error={fe.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <Input label="Commission rate (%)" type="number" step="0.01" min="0" max="50" value={f.rate} error={fe.rate} onChange={(e) => setF({ ...f, rate: e.target.value })} />
          {editing === "new" && (
            <Select label="Parent (optional)" value={f.parent} onChange={(e) => setF({ ...f, parent: e.target.value })}>
              <option value="">None</option>
              {cats?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          )}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
          <Button loading={busy} onClick={save}>Save</Button>
        </div>
      </Modal>
      <Modal open={!!deleting} title="Delete category?" onClose={() => setDeleting(null)}>
        <p className="text-sm text-gray-600">Delete “{deleting?.name}”? Categories that still have products cannot be deleted.</p>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button>
          <Button variant="danger" loading={busy} onClick={confirmDelete}>Delete</Button>
        </div>
      </Modal>
    </div>
  );
}
