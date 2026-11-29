"use client";
import { t as tr } from "@/lib/i18n";
import { useRef, useState } from "react";
import { Eye, FileDown, ImagePlus, Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface T { id: string; doc_type: string; language: string; version: number; title: string; legal_text: string; footer_text: string; status: string; activated_at: string | null;
  has_logo: boolean; is_mine: boolean; placeholders_used: string[] }
interface Ph { name: string; token: string; description: string }
const TYPES = ["CONTRACT", "TICKET", "LOAN_RECEIPT", "PAYMENT_RECEIPT", "RENEWAL", "REDEMPTION_RECEIPT", "NOTICE", "STATEMENT", "CUSTOMER_STATEMENT", "DISPOSAL_RECEIPT", "RECONCILIATION", "REFUND_RECEIPT"];

export default function Templates() {
  const { can } = useSession();
  const { data, error, reload } = useApi<T[]>("/document-templates");
  const { data: phs } = useApi<Ph[]>("/document-templates/placeholders");
  const [edit, setEdit] = useState<Partial<T> | null>(null);
  const [preview, setPreview] = useState<{ t: T; html: string } | null>(null);
  const legalRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [logoFor, setLogoFor] = useState<string | null>(null);
  if (error) return <ErrorState error={error} retry={reload} />;

  const showPreview = async (t: T) => {
    try { const b = await api.blob("GET", `/document-templates/${t.id}/preview`); setPreview({ t, html: await b.text() }); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const pdf = async (t: T) => {
    try { const b = await api.blob("GET", `/document-templates/${t.id}/preview?format=pdf`); window.open(URL.createObjectURL(b), "_blank", "noopener"); }
    catch (e) { toast.error(errorMessage(e)); }
  };
  const insert = (token: string) => {
    if (!edit) return;
    const el = legalRef.current, text = edit.legal_text ?? "";
    const at = el ? el.selectionStart : text.length;
    setEdit({ ...edit, legal_text: text.slice(0, at) + token + text.slice(at) });
  };
  const upload = async (file: File) => {
    if (!logoFor) return;
    const form = new FormData(); form.append("file", file);
    try { await api.upload(`/document-templates/${logoFor}/logo`, form); toast.success(tr("Logo added to the draft")); reload(); }
    catch (e) { toast.error(errorMessage(e)); } finally { setLogoFor(null); if (fileRef.current) fileRef.current.value = ""; }
  };

  return (
    <>
      <PageHeader title={tr("Document templates")} crumbs={[{ label: "Documents" }, { label: "Templates" }]}
        description="Versioned per document type and language, on a fixed system layout. Owner-supplied legal text may use {{placeholders}} from a fixed list; text and values are inserted escaped (no scripts or HTML). A different user must activate a new version. Amounts always come from the ledger."
        actions={can("template.manage") && <Button onClick={() => setEdit({ doc_type: "CONTRACT", language: "en", title: "", legal_text: "", footer_text: "" })}><Plus /> {tr("New version")}</Button>} />
      <Alert tone="warning" className="mb-4">{tr("The seeded legal text is a placeholder and has not been reviewed by the legal adviser (OQ-03). Khmer templates require approved translations (AS-04).")}</Alert>
      <input ref={fileRef} type="file" accept="image/png,image/jpeg" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <Card><Table><THead><TR><TH>{tr("Type")}</TH><TH>{tr("Language")}</TH><TH>{tr("Version")}</TH><TH>{tr("Title")}</TH><TH>{tr("Placeholders")}</TH><TH>{tr("Status")}</TH><TH /></TR></THead>
        <TBody>{data?.map((t) => <TR key={t.id}><TD className="font-medium">{t.doc_type}</TD><TD>{t.language}</TD><TD>v{t.version}</TD>
          <TD>{t.title}{t.has_logo && <Badge className="ml-1">logo</Badge>}</TD>
          <TD className="text-xs text-muted-foreground">{t.placeholders_used.length ? t.placeholders_used.join(", ") : "—"}</TD><TD><StatusBadge status={t.status} /></TD>
          <TD className="space-x-1 text-right whitespace-nowrap">
            <Button size="sm" variant="ghost" onClick={() => showPreview(t)}><Eye /> {tr("Preview")}</Button>
            {can("template.manage") && <Button size="sm" variant="ghost" onClick={() => setEdit({ ...t, id: undefined, status: undefined })}>{tr("New version from this")}</Button>}
            {t.status === "DRAFT" && t.is_mine && can("template.manage") && <Button size="sm" variant="ghost" onClick={() => { setLogoFor(t.id); fileRef.current?.click(); }}><ImagePlus /> {tr("Logo")}</Button>}
            {t.status === "DRAFT" && !t.is_mine && can("template.manage") && <Button size="sm" onClick={async () => { try { await api.post(`/document-templates/${t.id}/activate`); toast.success(tr("Activated")); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Activate")}</Button>}
            {t.status === "DRAFT" && t.is_mine && <span className="text-xs text-muted-foreground">{tr("awaiting another user")}</span>}
          </TD></TR>)}</TBody></Table></Card>

      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent wide title={tr("New template version")}>
        {edit && <><div className="grid gap-3 sm:grid-cols-3">
          <Field label={tr("Type")}><NativeSelect value={edit.doc_type} onChange={(e) => setEdit({ ...edit, doc_type: e.target.value })}>{TYPES.map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
          <Field label={tr("Language")}><NativeSelect value={edit.language} onChange={(e) => setEdit({ ...edit, language: e.target.value })}><option value="en">{tr("English")}</option><option value="km">{tr("Khmer")}</option></NativeSelect></Field>
          <Field label={tr("Title")}><Input value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field></div>
          <Field label={tr("Legal text (owner-supplied)")} hint="Printed as plain text under “Terms”, marked as owner-supplied with this version number."><Textarea ref={legalRef} rows={8} value={edit.legal_text} onChange={(e) => setEdit({ ...edit, legal_text: e.target.value })} /></Field>
          {!!phs?.length && <div className="flex flex-wrap gap-1"><span className="mr-1 text-xs text-muted-foreground">{tr("Insert:")}</span>{phs.map((p) => <button key={p.name} type="button" title={p.description}
            className="cursor-pointer rounded border px-1.5 py-0.5 font-mono text-[11px] hover:bg-accent" onClick={() => insert(p.token)}>{p.token}</button>)}</div>}
          <Field label={tr("Footer")}><Input value={edit.footer_text} onChange={(e) => setEdit({ ...edit, footer_text: e.target.value })} /></Field>
          <p className="text-xs text-muted-foreground">{tr("Save the draft, then preview it and add a logo. Another user with template permission reviews the preview and activates it.")}</p>
          <div className="flex justify-end"><Button disabled={!edit.title} onClick={async () => { try { await api.post("/document-templates", { doc_type: edit.doc_type, language: edit.language, title: edit.title, legal_text: edit.legal_text ?? "", footer_text: edit.footer_text ?? "" }); setEdit(null); reload(); toast.success(tr("Draft created — another user must activate it")); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Save draft")}</Button></div></>}
      </DialogContent></Dialog>

      <Dialog open={!!preview} onOpenChange={(o) => !o && setPreview(null)}><DialogContent wide title={preview ? `${preview.t.doc_type} v${preview.t.version} (${preview.t.language}) — specimen` : ""}>
        {preview && <>
          <p className="text-xs text-muted-foreground">{tr("Specimen data only. Nothing is numbered, stored or added to the document register. The PDF shows the exact print layout.")}</p>
          <iframe title={tr("Template preview")} sandbox="" srcDoc={preview.html} className="h-[60vh] w-full rounded-md border bg-white" />
          <div className="flex justify-end"><Button variant="outline" onClick={() => pdf(preview.t)}><FileDown /> {tr("Specimen PDF")}</Button></div></>}
      </DialogContent></Dialog>
    </>
  );
}
