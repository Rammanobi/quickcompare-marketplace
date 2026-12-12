"use client";

import { useEffect, useRef, useState } from "react";
import { api, CompareSearchOut, Platform } from "@/lib/api";
import { errMsg, minutesAgo } from "@/lib/format";
import { CompareCard } from "@/components/CompareCard";
import { Badge, EmptyState, ErrorBox, Input, Loading, Select, Toggle, cx } from "@/components/ui";

const QUICK = ["milk", "salt", "atta", "oil", "maggi"];
// Count user-visible characters (code points), so an emoji is 1 char like the API counts it.
const charLen = (s: string) => [...s].length;

export default function ComparePage() {
  const [input, setInput] = useState("milk");
  const [q, setQ] = useState("milk");
  const [pincodes, setPincodes] = useState<string[]>([]);
  const [pincode, setPincode] = useState("");
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [sort, setSort] = useState("price");
  const [inStock, setInStock] = useState(false);
  const [data, setData] = useState<CompareSearchOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [metaReady, setMetaReady] = useState(false);
  const [nonce, setNonce] = useState(0);
  const reqId = useRef(0);

  // load pincodes + platforms once
  useEffect(() => {
    (async () => {
      const [p, pl] = await Promise.allSettled([api.pincodes(), api.platforms()]);
      if (p.status === "fulfilled") {
        setPincodes(p.value.pincodes);
        setPincode(p.value.default);
      }
      if (pl.status === "fulfilled") setPlatforms(pl.value.filter((x) => x.is_active));
      setMetaReady(true);
    })();
  }, []);

  // debounce the search box
  useEffect(() => {
    const t = setTimeout(() => setQ(input.trim()), 350);
    return () => clearTimeout(t);
  }, [input]);

  // fetch results
  useEffect(() => {
    if (!metaReady) return;
    if (charLen(q) < 2) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setData(null);
      setError(null);
      return;
    }
    const id = ++reqId.current;
    setLoading(true);
    setError(null);
    api
      .compareSearch({
        q,
        pincode: pincode || undefined,
        sort,
        in_stock_only: inStock || undefined,
        platforms: selected.length ? selected.join(",") : undefined,
      })
      .then((d) => id === reqId.current && setData(d))
      .catch((e) => id === reqId.current && (setError(errMsg(e)), setData(null)))
      .finally(() => id === reqId.current && setLoading(false));
  }, [metaReady, q, pincode, sort, inStock, selected, nonce]);

  const toggle = (code: string) => setSelected((s) => (s.includes(code) ? s.filter((c) => c !== code) : [...s, code]));
  const fresh = data?.data_freshness;

  return (
    <div>
      <section className="mb-6 rounded-2xl bg-gradient-to-br from-emerald-50 to-white p-5 sm:p-8">
        <h1 className="text-2xl font-extrabold tracking-tight sm:text-4xl">Find the cheapest groceries, instantly.</h1>
        <p className="mt-1 text-sm text-gray-600 sm:text-base">Compare prices across Blinkit, Zepto and Instamart for your pincode.</p>
        <div className="mt-4 grid gap-3 md:grid-cols-[1fr_auto_auto]">
          <Input
            type="search"
            aria-label="Search products"
            placeholder="Search milk, atta, maggi…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && setQ(input.trim())}
          />
          <Select aria-label="Pincode" value={pincode} onChange={(e) => setPincode(e.target.value)}>
            {pincodes.length === 0 && <option value="">Pincode</option>}
            {pincodes.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </Select>
          <Select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="price">Sort: Lowest price</option>
            <option value="unit_price">Sort: Unit price</option>
            <option value="savings">Sort: Biggest savings</option>
          </Select>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <Toggle checked={inStock} onChange={setInStock} label="In stock only" />
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Platforms">
            {platforms.map((p) => (
              <button
                key={p.code}
                onClick={() => toggle(p.code)}
                aria-pressed={selected.includes(p.code)}
                className={cx(
                  "rounded-full border px-3 py-1 text-xs font-medium",
                  selected.includes(p.code) ? "border-primary bg-primary text-white" : "border-gray-300 bg-white hover:border-primary",
                )}
              >
                {p.name}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-gray-500">Try:</span>
          {QUICK.map((w) => (
            <button
              key={w}
              onClick={() => { setInput(w); setQ(w); }}
              className="rounded-full bg-white px-3 py-1 text-xs font-medium capitalize ring-1 ring-gray-200 hover:ring-primary"
            >
              {w}
            </button>
          ))}
        </div>
      </section>

      {fresh?.is_stale && (
        <div role="status" className="mb-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
          <strong>Prices may be out of date.</strong>{" "}
          {fresh.age_minutes != null ? `Last refreshed about ${Math.round(fresh.age_minutes)} minutes ago.` : "We could not confirm when prices were last refreshed."}
        </div>
      )}

      {loading && <Loading label="Comparing prices…" />}
      {!loading && error && <ErrorBox message={error} onRetry={() => setNonce((n) => n + 1)} />}
      {!loading && !error && charLen(q) < 2 && (
        <EmptyState icon="🔎" title="Search for a product" hint={q.length > 0 ? `“${q}” is too short. Type at least 2 characters, or tap one of the quick searches above.` : "Type at least 2 characters, or tap one of the quick searches above."} />
      )}
      {!loading && !error && charLen(q) >= 2 && data && data.results.length === 0 && (
        <EmptyState icon="🧺" title={`No results for “${data.query}”`} hint="Try a different spelling, another pincode, or turn off the filters." />
      )}
      {!loading && !error && charLen(q) >= 2 && data && data.results.length > 0 && (
        <>
          <p className="mb-3 text-sm text-gray-600">
            {data.results.length} product{data.results.length > 1 ? "s" : ""} for “{data.query}” in <Badge>{data.pincode}</Badge>
            {fresh?.last_scraped_at && <span className="ml-2 text-gray-500" data-testid="freshness">· Updated {minutesAgo(fresh.last_scraped_at)}</span>}
          </p>
          <div className="grid gap-4 lg:grid-cols-2">
            {data.results.map((r) => (
              <CompareCard key={r.canonical_product_id} r={r} />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
