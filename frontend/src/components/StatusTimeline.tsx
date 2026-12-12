import { SubOrderStatus } from "@/lib/api";
import { cx } from "./ui";

const STEPS: SubOrderStatus[] = ["pending", "accepted", "shipped", "delivered"];

export function StatusTimeline({ status }: { status: SubOrderStatus }) {
  if (status === "cancelled") {
    return <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">This sub-order was cancelled.</p>;
  }
  const idx = STEPS.indexOf(status);
  return (
    <ol className="flex items-center" aria-label="Order progress">
      {STEPS.map((s, i) => (
        <li key={s} className="flex flex-1 items-center last:flex-none">
          <div className="flex flex-col items-center">
            <span className={cx("flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold", i <= idx ? "bg-primary text-white" : "bg-gray-200 text-gray-500")}>
              {i < idx ? "✓" : i + 1}
            </span>
            <span className={cx("mt-1 text-[11px] capitalize", i <= idx ? "font-medium text-ink" : "text-gray-400")}>{s}</span>
          </div>
          {i < STEPS.length - 1 && <span className={cx("mx-1 mb-4 h-0.5 flex-1", i < idx ? "bg-primary" : "bg-gray-200")} />}
        </li>
      ))}
    </ol>
  );
}
