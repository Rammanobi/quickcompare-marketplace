"use client";

import { useEffect, useRef, useState } from "react";
import { api, CategoryOut, Page, ProductOut } from "@/lib/api";
import { errMsg } from "@/lib/format";
import { ProductCard } from "@/components/ProductCard";
import { EmptyState, ErrorBox, Input, Loading, PageTitle, Pagination, Select, Toggle } from "@/components/ui";

export default function ShopPage() {
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [cats, setCats] = useState<CategoryOut[]>([]);
  const [category, setCategory] = useState("");
  const [minP, setMinP] = useState("");
  const [maxP, setMaxP] = useState("");
  const [inStock, setInStock] = useState(false);
  const [sort, setSort] = useState("relevance");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<ProductOut> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const reqId = useRef(0);

  useEffect(() => {
    api.categories().then(setCats).catch(() => {});
  }, []);

  useEffect(() => {
    const t = setTimeout(() => { setQ(input.trim()); setPage(1); }, 350);
    return () => clearTimeout(t);
  }, [input]);

  const priceErr =
    minP !== "" && maxP !== "" && Number(minP) > Number(maxP)
      ? "Min price can't be more than max price."
      : (minP !== "" && Number(minP) < 0) || (maxP !== "" && Number(maxP) < 0)
        ? "Prices can't be negative."
        : null;

  useEffect(() => {
    // debounce price inputs
    const id = ++reqId.current;
    if (priceErr) return;
    const t = setTimeout(() => {
      setLoading(true);
      setError(null);
      api
        .products({ q, category, min_price: minP, max_price: maxP, in_stock: inStock || undefined, sort, page, page_size: 12 })
        .then((d) => id === reqId.current && setData(d))
        .catch((e) => id === reqId.current && setError(errMsg(e)))
        .finally(() => id === reqId.current && setLoading(false));
    }, 200);
    return () => clearTimeout(t);
  }, [q, category, minP, maxP, inStock, sort, page, nonce, priceErr]);

  const reset = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };

  return (
    <div>
      <PageTitle sub="Groceries from local vendors, delivered by the seller.">Shop</PageTitle>
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_1fr_1fr]">
        <Input aria-label="Search products" type="search" placeholder="Search products…" value={input} onChange={(e) => setInput(e.target.value)} />
        <Select aria-label="Category" value={category} onChange={(e) => reset(setCategory)(e.target.value)}>
          <option value="">All categories</option>
          {cats.map((c) => <option key={c.id} value={c.slug}>{c.name}</option>)}
        </Select>
        <Input aria-label="Min price" type="number" min={0} placeholder="Min ₹" value={minP} onChange={(e) => reset(setMinP)(e.target.value)} />
        <Input aria-label="Max price" type="number" min={0} placeholder="Max ₹" value={maxP} onChange={(e) => reset(setMaxP)(e.target.value)} />
        <Select aria-label="Sort" value={sort} onChange={(e) => reset(setSort)(e.target.value)}>
          <option value="relevance">Relevance</option>
          <option value="price_asc">Price: low to high</option>
          <option value="price_desc">Price: high to low</option>
          <option value="newest">Newest</option>
          <option value="discount">Biggest discount</option>
        </Select>
      </div>
      <div className="mb-4"><Toggle checked={inStock} onChange={reset(setInStock)} label="In stock only" /></div>

      {priceErr && <p role="alert" className="mb-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">{priceErr}</p>}
      {!priceErr && loading && <Loading label="Loading products…" />}
      {!priceErr && !loading && error && <ErrorBox message={error} onRetry={() => setNonce((n) => n + 1)} />}
      {!priceErr && !loading && !error && data && data.items.length === 0 && (
        <EmptyState icon="🛍️" title="No products found" hint="Try clearing some filters." />
      )}
      {!priceErr && !loading && !error && data && data.items.length > 0 && (
        <>
          <p className="mb-3 text-sm text-gray-600">{data.total} product{data.total !== 1 ? "s" : ""}</p>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
            {data.items.map((p) => <ProductCard key={p.id} p={p} />)}
          </div>
          <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />
        </>
      )}
    </div>
  );
}
