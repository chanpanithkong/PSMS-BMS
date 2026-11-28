"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface T { id: string; doc_type: string; language: string; version: number; title: string; legal_text: string; footer_text: string; status: string; activated_at: string | null }
const TYPES = ["CONTRACT", "TICKET", "LOAN_RECEIPT", "PAYMENT_RECEIPT", "RENEWAL", "REDEMPTION_RECEIPT", "NOTICE", "STATEMENT", "CUSTOMER_STATEMENT", "DISPOSAL_RECEIPT", "RECONCILIATION", "REFUND_RECEIPT"];

export default function Templates() {
  const { can } = useSession();
  const { data, error, reload } = useApi<T[]>("/document-templates");
  const [edit, setEdit] = useState<Partial<T> | null>(null);
  if (error) return <ErrorState error={error} retry={reload} />;
  return (
    <>
      <PageHeader title="Document templates" crumbs={[{ label: "Documents" }, { label: "Templates" }]}
        description="Versioned per document type and language. Owner-supplied legal text is inserted as escaped text (no scripts or HTML). A different user must activate a new version. Amounts always come from the ledger."
        actions={can("template.manage") && <Button onClick={() => setEdit({ doc_type: "CONTRACT", language: "en", title: "", legal_text: "", footer_text: "" })}><Plus /> New version</Button>} />
      <Alert tone="warning" className="mb-4">The seeded legal text is a placeholder and has not been reviewed by the legal adviser (OQ-03). Khmer templates require approved translations (AS-04).</Alert>
      <Card><Table><THead><TR><TH>Type</TH><TH>Language</TH><TH>Version</TH><TH>Title</TH><TH>Status</TH><TH /></TR></THead>
        <TBody>{data?.map((t) => <TR key={t.id}><TD className="font-medium">{t.doc_type}</TD><TD>{t.language}</TD><TD>v{t.version}</TD><TD>{t.title}</TD><TD><StatusBadge status={t.status} /></TD>
          <TD className="space-x-1 text-right"><Button size="sm" variant="ghost" onClick={() => setEdit({ ...t, id: undefined, status: undefined })}>New version from this</Button>
            {t.status === "DRAFT" && can("template.manage") && <Button size="sm" onClick={async () => { try { await api.post(`/document-templates/${t.id}/activate`); toast.success("Activated"); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>Activate</Button>}</TD></TR>)}</TBody></Table></Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent wide title="New template version">
        {edit && <><div className="grid gap-3 sm:grid-cols-3">
          <Field label="Type"><NativeSelect value={edit.doc_type} onChange={(e) => setEdit({ ...edit, doc_type: e.target.value })}>{TYPES.map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
          <Field label="Language"><NativeSelect value={edit.language} onChange={(e) => setEdit({ ...edit, language: e.target.value })}><option value="en">English</option><option value="km">Khmer</option></NativeSelect></Field>
          <Field label="Title"><Input value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field></div>
          <Field label="Legal text (owner-supplied)"><Textarea rows={8} value={edit.legal_text} onChange={(e) => setEdit({ ...edit, legal_text: e.target.value })} /></Field>
          <Field label="Footer"><Input value={edit.footer_text} onChange={(e) => setEdit({ ...edit, footer_text: e.target.value })} /></Field>
          <div className="flex justify-end"><Button disabled={!edit.title} onClick={async () => { try { await api.post("/document-templates", { doc_type: edit.doc_type, language: edit.language, title: edit.title, legal_text: edit.legal_text ?? "", footer_text: edit.footer_text ?? "" }); setEdit(null); reload(); toast.success("Draft created — another user must activate it"); } catch (e) { toast.error(errorMessage(e)); } }}>Save draft</Button></div></>}
      </DialogContent></Dialog>
    </>
  );
}
