"use client";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Printer } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, openFile } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge, NativeSelect } from "@/components/ui/primitives";
import { DataTable, PageHeader } from "@/components/common";

interface D { id: string; document_number: string; doc_type: string; contract_id: string | null; contract_number: string | null; template_version: number; language: string; sha256: string; generated_at: string; is_reprint: boolean; generated_by: string }
const cols: ColumnDef<D, unknown>[] = [
  { header: "Number", cell: ({ row }) => <span>{row.original.document_number} {row.original.is_reprint && <Badge>Copy</Badge>}</span> },
  { header: "Type", accessorKey: "doc_type" },
  { header: "Contract", cell: ({ row }) => row.original.contract_id ? <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> : "—" },
  { header: "Template", cell: ({ row }) => `v${row.original.template_version} · ${row.original.language}` },
  { header: "Generated", cell: ({ row }) => new Date(row.original.generated_at).toLocaleString() }, { header: "By", accessorKey: "generated_by" },
  { header: "SHA-256", cell: ({ row }) => <span className="font-mono text-[10px] text-muted-foreground">{row.original.sha256.slice(0, 12)}…</span> },
  { header: "", id: "o", cell: ({ row }) => <Button size="sm" variant="ghost" onClick={() => openFile(`/documents/${row.original.id}/pdf`).catch((e) => toast.error(errorMessage(e)))}><Printer /> Open</Button> },
];

export default function Documents() {
  const [type, setType] = useState("");
  return (
    <>
      <PageHeader title="Generated documents" crumbs={[{ label: "Documents" }]} description="Register of official documents with template version and checksum. Files are immutable; reprints are logged and marked COPY (FR-DOC-007)." />
      <DataTable<D> path="/documents" query={{ doc_type: type || undefined }} columns={cols}
        toolbar={<NativeSelect className="w-56" value={type} onChange={(e) => setType(e.target.value)} aria-label="Type"><option value="">All types</option>
          {["CONTRACT", "TICKET", "LOAN_RECEIPT", "PAYMENT_RECEIPT", "RENEWAL", "REDEMPTION_RECEIPT", "NOTICE", "STATEMENT", "DISPOSAL_RECEIPT", "REFUND_RECEIPT"].map((t) => <option key={t}>{t}</option>)}</NativeSelect>} />
    </>
  );
}
