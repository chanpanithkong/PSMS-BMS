"use client";
import { t as tr } from "@/lib/i18n";
/** My background report exports (FR-RPT-007): status, download until expiry. Refreshes while any export is running. */
import { useEffect } from "react";
import { Download, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, openFile } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/primitives";
import { StatusBadge, useApi } from "@/components/common";

export interface ExportJob { id: string; code: string; format: "xlsx" | "pdf"; status: string; requested_at: string; finished_at: string | null; rows: number | null; name: string | null;
  bytes: number | null; expires_at: string | null; error: string | null }

const size = (b: number | null) => b == null ? "" : b > 1_048_576 ? `${(b / 1_048_576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`;

export function ReportExports({ refreshKey }: { refreshKey: number }) {
  const { data, reload } = useApi<ExportJob[]>("/reports/exports/mine");
  const busy = data?.some((e) => ["QUEUED", "RUNNING", "RETRYING"].includes(e.status));
  useEffect(() => { reload(); }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!busy) return; const t = setInterval(reload, 4000); return () => clearInterval(t); }, [busy, reload]);
  if (!data?.length) return null;
  return (
    <Card className="p-3">
      <p className="mb-2 flex items-center gap-2 text-sm font-medium">My exports {busy && <Loader2 className="size-3.5 animate-spin text-muted-foreground" />}</p>
      <ul className="space-y-2">{data.slice(0, 12).map((e) => (
        <li key={e.id} className="rounded-md border p-2 text-xs">
          <div className="flex items-center justify-between gap-2"><span className="font-medium">{e.code} · {e.format.toUpperCase()}</span><StatusBadge status={e.status} /></div>
          <p className="mt-0.5 text-muted-foreground">{new Date(e.requested_at).toLocaleString()}{e.rows != null && ` · ${e.rows} rows`}{e.bytes != null && ` · ${size(e.bytes)}`}</p>
          {e.status === "READY" && <div className="mt-1 flex items-center justify-between gap-2">
            <span className="text-muted-foreground">until {e.expires_at && new Date(e.expires_at).toLocaleString()}</span>
            <Button size="sm" variant="outline" className="h-7" onClick={async () => { try { await openFile(`/reports/exports/${e.id}/download`, { download: `${e.code}.${e.format}` }); } catch (err) { toast.error(errorMessage(err)); reload(); } }}><Download /> {tr("Download")}</Button></div>}
          {e.error && <p className="mt-1 text-destructive">{e.error}</p>}
        </li>))}</ul>
      <p className="mt-2 text-[11px] text-muted-foreground">{tr("Files are deleted when they expire. You are notified when an export is ready.")}</p>
    </Card>
  );
}
