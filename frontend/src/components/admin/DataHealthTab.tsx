"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Page, ScrapeRun } from "@/lib/api";
import { dateTime, errMsg } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Loading, Pagination, StatusBadge, Table, Td, Th, useToast } from "@/components/ui";

export function DataHealthTab() {
  const toast = useToast();
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<ScrapeRun> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.adminScrapeRuns({ page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [page]);
  useEffect(() => { load(); }, [load]);

  async function run() {
    setBusy(true);
    try {
      await api.adminRunScrape();
      toast("Refresh started. Reload the table in a few seconds.", "success");
      setTimeout(load, 3000);
    } catch (e) { toast(errMsg(e), "error"); }
    finally { setBusy(false); }
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-gray-600">Recent price-scrape runs across platforms.</p>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={load}>Reload</Button>
          <Button loading={busy} onClick={run}>Run refresh now</Button>
        </div>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState icon="🩺" title="No scrape runs yet" />}
      {data && data.items.length > 0 && (
        <Card>
          <Table>
            <thead className="bg-gray-50"><tr><Th>#</Th><Th>Platform</Th><Th>Mode</Th><Th>Status</Th><Th>Units</Th><Th>Failed</Th><Th>Items</Th><Th>Stop reason</Th><Th>Started</Th><Th>Finished</Th></tr></thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id} className="border-t border-gray-100">
                  <Td>{r.id}</Td><Td className="font-medium">{r.platform}</Td><Td>{r.mode}</Td>
                  <Td><StatusBadge status={r.status} /></Td>
                  <Td>{r.units_total}</Td><Td className={r.units_failed ? "font-semibold text-red-600" : ""}>{r.units_failed}</Td>
                  <Td>{r.items_seen}</Td><Td>{r.stop_reason ?? "—"}</Td>
                  <Td className="whitespace-nowrap">{dateTime(r.started_at)}</Td><Td className="whitespace-nowrap">{dateTime(r.finished_at)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}
    </div>
  );
}
