import { CompareResult } from "@/lib/api";
import { minutesAgo, money } from "@/lib/format";
import { Badge, Card, ProductImage, Table, Td, Th, cx } from "./ui";

export function CompareCard({ r }: { r: CompareResult }) {
  const savings = Number(r.savings ?? 0);
  const pct = r.savings_pct === null || r.savings_pct === undefined ? null : Number(r.savings_pct);
  return (
    <Card className="overflow-hidden">
      <div className="flex items-start gap-3 p-4">
        <ProductImage name={r.name} src={r.image_url} className="h-16 w-16 shrink-0 rounded-lg text-xl" />
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold leading-snug">{r.name}</h3>
          <p className="text-sm text-gray-500">
            {[r.brand, r.quantity].filter(Boolean).join(" · ") || "—"}
          </p>
        </div>
        {savings > 0 && (
          <Badge tone="green" className="shrink-0 !text-sm !px-2.5 !py-1">
            Save {money(savings)}
            {pct !== null && !Number.isNaN(pct) ? ` (${Math.round(pct * 10) / 10}%)` : ""}
          </Badge>
        )}
      </div>
      <Table className="border-t border-gray-100">
        <thead className="bg-gray-50">
          <tr>
            <Th>Platform</Th>
            <Th>Price</Th>
            <Th>Stock</Th>
            <Th>ETA</Th>
            <Th>Unit price</Th>
            <Th>Updated</Th>
          </tr>
        </thead>
        <tbody>
          {r.offers.map((o) => (
            <tr
              key={o.platform.code + o.title}
              className={cx("border-t border-gray-100", o.is_lowest && "bg-lowest", !o.in_stock && "text-gray-400 opacity-60")}
            >
              <Td>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium">{o.platform.name}</span>
                  {o.is_lowest && <Badge tone="pink" className="!bg-white/70 font-semibold">Lowest</Badge>}
                </div>
              </Td>
              <Td className="whitespace-nowrap">
                <span className="font-semibold">{money(o.price)}</span>
                {o.mrp && Number(o.mrp) > Number(o.price) && (
                  <>
                    {" "}
                    <span className="text-xs text-gray-500 line-through">{money(o.mrp)}</span>
                    {!!o.discount_pct && <span className="ml-1 text-xs font-medium text-primary-dark">{o.discount_pct}% off</span>}
                  </>
                )}
              </Td>
              <Td>{o.in_stock ? <Badge tone="green">In stock</Badge> : <Badge tone="gray">Out of stock</Badge>}</Td>
              <Td className="whitespace-nowrap">{o.eta_minutes != null ? `${o.eta_minutes} min` : "—"}</Td>
              <Td className="whitespace-nowrap">{o.unit_price ?? "—"}</Td>
              <Td className="whitespace-nowrap text-xs">
                {minutesAgo(o.last_updated)}
                {o.is_stale && <Badge tone="amber" className="ml-1.5">Stale</Badge>}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
    </Card>
  );
}
