"use client";

import { useCallback, useEffect, useState } from "react";
import { api, Page, VendorOut } from "@/lib/api";
import { dateTime, errMsg } from "@/lib/format";
import { Button, Card, EmptyState, ErrorBox, Loading, Modal, Pagination, Select, StatusBadge, Table, Td, Textarea, Th, useToast } from "@/components/ui";

export function VendorsTab() {
  const toast = useToast();
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<VendorOut> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<VendorOut | null>(null);
  const [reason, setReason] = useState("");

  const load = useCallback(() => {
    api.adminVendors({ status, page }).then((d) => { setData(d); setError(null); }).catch((e) => setError(errMsg(e)));
  }, [status, page]);
  useEffect(() => { load(); }, [load]);

  async function approve(v: VendorOut) {
    setBusy(v.id);
    try { await api.adminApproveVendor(v.id); toast(`${v.business_name} approved`, "success"); load(); }
    catch (e) { toast(errMsg(e), "error"); }
    finally { setBusy(null); }
  }
  async function reject() {
    if (!rejecting || reason.trim().length < 3) return;
    setBusy(rejecting.id);
    try { await api.adminRejectVendor(rejecting.id, reason.trim()); toast(`${rejecting.business_name} rejected`, "success"); setRejecting(null); setReason(""); load(); }
    catch (e) { toast(errMsg(e), "error"); }
    finally { setBusy(null); }
  }

  return (
    <div>
      <div className="mb-4 max-w-xs">
        <Select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
          <option value="">All statuses</option>
          <option value="pending">Pending</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </Select>
      </div>
      {error && <ErrorBox message={error} onRetry={load} />}
      {!data && !error && <Loading />}
      {data && data.items.length === 0 && <EmptyState icon="🏪" title="No vendors" />}
      {data && data.items.length > 0 && (
        <Card>
          <Table>
            <thead className="bg-gray-50"><tr><Th>Business</Th><Th>Contact</Th><Th>GSTIN</Th><Th>Registered</Th><Th>Status</Th><Th /></tr></thead>
            <tbody>
              {data.items.map((v) => (
                <tr key={v.id} className="border-t border-gray-100">
                  <Td><div className="font-medium">{v.business_name}</div>{v.rejection_reason && <div className="text-xs text-red-600">{v.rejection_reason}</div>}</Td>
                  <Td><div>{v.email}</div><div className="text-xs text-gray-500">{v.phone ?? ""}</div></Td>
                  <Td>{v.gstin ?? "—"}</Td>
                  <Td className="whitespace-nowrap">{dateTime(v.created_at)}</Td>
                  <Td><StatusBadge status={v.status} /></Td>
                  <Td className="whitespace-nowrap text-right">
                    {v.status !== "approved" && <Button size="sm" loading={busy === v.id} onClick={() => approve(v)}>Approve</Button>}{" "}
                    {v.status !== "rejected" && <Button size="sm" variant="danger" disabled={busy === v.id} onClick={() => { setRejecting(v); setReason(""); }}>Reject</Button>}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} onChange={setPage} />}
      <Modal open={!!rejecting} title={`Reject ${rejecting?.business_name ?? ""}`} onClose={() => setRejecting(null)}>
        <Textarea label="Reason (shown to the vendor)" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} error={reason && reason.trim().length < 3 ? "At least 3 characters" : undefined} />
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setRejecting(null)}>Cancel</Button>
          <Button variant="danger" disabled={reason.trim().length < 3} loading={busy === rejecting?.id} onClick={reject}>Reject vendor</Button>
        </div>
      </Modal>
    </div>
  );
}
