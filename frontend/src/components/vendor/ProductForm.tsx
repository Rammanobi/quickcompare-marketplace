"use client";

import { useState } from "react";
import { api, ApiError, CategoryOut, ProductInput, ProductOut } from "@/lib/api";
import { fieldErrors } from "@/components/AuthForm";
import { errMsg } from "@/lib/format";
import { Button, ErrorBox, Input, Select, Textarea } from "@/components/ui";

export function ProductForm({ product, categories, onSaved, onCancel }: { product: ProductOut | null; categories: CategoryOut[]; onSaved: (p: ProductOut) => void; onCancel: () => void }) {
  const [f, setF] = useState({
    name: product?.name ?? "",
    category_id: product ? String(product.category.id) : "",
    price: product?.price ?? "",
    mrp: product?.mrp ?? "",
    stock: product ? String(product.stock) : "0",
    brand: product?.brand ?? "",
    unit_label: product?.unit_label ?? "",
    description: product?.description ?? "",
  });
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  function validate() {
    const e: Record<string, string> = {};
    const price = Number(f.price);
    const mrp = Number(f.mrp);
    if (!f.name.trim()) e.name = "Name is required";
    if (!f.category_id) e.category_id = "Choose a category";
    if (f.price === "" || Number.isNaN(price) || price <= 0) e.price = "Enter a price above 0";
    if (f.mrp === "" || Number.isNaN(mrp) || mrp <= 0) e.mrp = "Enter an MRP above 0";
    if (!e.price && !e.mrp && price > mrp) e.price = "Price cannot be higher than MRP";
    if (!product) {
      const s = Number(f.stock);
      if (f.stock === "" || !Number.isInteger(s) || s < 0) e.stock = "Stock must be a whole number, 0 or more";
    }
    setErrs(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    if (!validate()) return;
    setBusy(true);
    setError(null);
    const body: ProductInput = {
      name: f.name.trim(),
      category_id: Number(f.category_id),
      price: Number(f.price).toFixed(2),
      mrp: Number(f.mrp).toFixed(2),
      brand: f.brand.trim() || null,
      unit_label: f.unit_label.trim() || null,
      description: f.description.trim() || null,
    };
    try {
      const saved = product
        ? await api.vendorUpdateProduct(product.id, body)
        : await api.vendorCreateProduct({ ...body, stock: Number(f.stock) });
      onSaved(saved);
    } catch (err) {
      setError(errMsg(err));
      if (err instanceof ApiError) setErrs(fieldErrors(err.details));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-3">
      {error && <ErrorBox message={error} />}
      <Input label="Name *" value={f.name} error={errs.name} onChange={set("name")} />
      <Select label="Category *" value={f.category_id} error={errs.category_id} onChange={set("category_id")}>
        <option value="">Select…</option>
        {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </Select>
      <div className="grid grid-cols-2 gap-3">
        <Input label="Price (₹) *" type="number" step="0.01" min="0" value={f.price} error={errs.price} onChange={set("price")} />
        <Input label="MRP (₹) *" type="number" step="0.01" min="0" value={f.mrp} error={errs.mrp} onChange={set("mrp")} />
      </div>
      {!product && <Input label="Stock *" type="number" min="0" step="1" value={f.stock} error={errs.stock} onChange={set("stock")} />}
      <div className="grid grid-cols-2 gap-3">
        <Input label="Brand" value={f.brand} error={errs.brand} onChange={set("brand")} />
        <Input label="Unit label" placeholder="e.g. 1 kg" value={f.unit_label} error={errs.unit_label} onChange={set("unit_label")} />
      </div>
      <Textarea label="Description" rows={3} value={f.description} error={errs.description} onChange={set("description")} />
      <div className="flex justify-end gap-2 pt-1">
        <Button type="button" variant="secondary" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={busy}>{product ? "Save changes" : "Create product"}</Button>
      </div>
    </form>
  );
}
