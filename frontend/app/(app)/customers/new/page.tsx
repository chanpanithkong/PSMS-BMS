"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Input, NativeSelect, Textarea } from "@/components/ui/primitives";
import { Field, PageHeader, Section } from "@/components/common";

const schema = z.object({
  full_name_en: z.string().min(1, "Full name is required").max(200),
  full_name_km: z.string().max(200).optional(),
  date_of_birth: z.string().optional(), gender: z.string().optional(), nationality: z.string().optional(),
  address: z.string().optional(), occupation: z.string().optional(), notes: z.string().optional(),
  preferred_language: z.enum(["en", "km"]),
  contacts: z.array(z.object({ type: z.string(), value: z.string().min(3, "Enter a value"), is_primary: z.boolean(), consent_sms: z.boolean(), consent_email: z.boolean() })).min(1),
  identifications: z.array(z.object({
    id_type: z.string().min(2, "Choose a type"), id_number: z.string().min(3, "Enter the number"), issuer: z.string().optional(),
    issue_date: z.string().optional(), expiry_date: z.string().optional(), verified: z.boolean(), verification_method: z.string().optional(),
  })),
});
type F = z.infer<typeof schema>;
interface Dup { id: string; customer_number: string; full_name_en: string; status: string }

function clean(o: object): Record<string, unknown> {
  return Object.fromEntries(Object.entries(o).filter(([, x]) => x !== "" && x !== undefined));
}

export default function NewCustomer() {
  const { runtime, can } = useSession();
  const router = useRouter();
  const [dups, setDups] = useState<{ list: Dup[]; match: string; detail: string } | null>(null);
  const [reason, setReason] = useState("");
  const required = runtime?.required_customer_fields ?? [];
  const idTypes = runtime?.id_types ?? [];
  const { register, control, handleSubmit, formState: { errors, isSubmitting } } = useForm<F>({
    resolver: zodResolver(schema),
    defaultValues: { preferred_language: "en", contacts: [{ type: "MOBILE", value: "", is_primary: true, consent_sms: false, consent_email: false }], identifications: [] },
  });
  const contacts = useFieldArray({ control, name: "contacts" });
  const idents = useFieldArray({ control, name: "identifications" });
  const req = (f: string) => required.includes(f);

  const submit = handleSubmit(async (v) => {
    const body: Record<string, unknown> = { ...clean(v), contacts: v.contacts, identifications: v.identifications.map(clean) };
    if (dups) body[dups.match === "id" ? "duplicate_override_reason" : "confirm_possible_duplicate_reason"] = reason;
    try {
      const c = await api.post<{ id: string; customer_number: string }>("/customers", body);
      toast.success(tr("Customer {n} registered", { n: c.customer_number }));
      router.push(`/customers/${c.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "POSSIBLE_DUPLICATE")
        setDups({ list: e.problem.duplicates as Dup[], match: e.problem.match as string, detail: e.problem.detail });
      else toast.error(errorMessage(e));
    }
  });

  return (
    <>
      <PageHeader title={tr("Register customer")} crumbs={[{ label: "Customers", href: "/customers" }, { label: "Register" }]}
        description={tr("Mandatory fields follow the approved identification policy (BR-CUS-001). Sensitive data is visible only to permitted roles.")} />
      <form onSubmit={submit} className="grid gap-4 xl:grid-cols-3" noValidate>
        <div className="space-y-4 xl:col-span-2">
          <Section title={tr("Personal details")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={tr("Full name (Latin)")} required error={errors.full_name_en?.message}><Input {...register("full_name_en")} aria-invalid={!!errors.full_name_en} /></Field>
              <Field label={tr("Full name (Khmer)")} required={req("full_name_km")}><Input lang="km" {...register("full_name_km")} /></Field>
              <Field label={tr("Date of birth")} required={req("date_of_birth")}><Input type="date" {...register("date_of_birth")} /></Field>
              <Field label={tr("Gender")} required={req("gender")}><Input {...register("gender")} /></Field>
              <Field label={tr("Nationality")} required={req("nationality")}><Input {...register("nationality")} /></Field>
              <Field label={tr("Occupation")}><Input {...register("occupation")} /></Field>
              <Field label={tr("Preferred language")}><NativeSelect {...register("preferred_language")}><option value="en">{tr("English")}</option><option value="km">{tr("Khmer")}</option></NativeSelect></Field>
            </div>
            <div className="mt-4 grid gap-4">
              <Field label={tr("Address")} required={req("address")}><Textarea rows={2} {...register("address")} /></Field>
              <Field label={tr("Notes")}><Textarea rows={2} {...register("notes")} /></Field>
            </div>
          </Section>
          <Section title={tr("Identification")} description={tr("ID numbers are encrypted at rest and masked for most roles.")}
            actions={<Button type="button" size="sm" variant="outline" disabled={!idTypes.length}
              onClick={() => idents.append({ id_type: idTypes[0] ?? "", id_number: "", verified: false })}><Plus /> {tr("Add ID")}</Button>}>
            {!idTypes.length && <Alert tone="warning" title={tr("Identification policy pending")}>{tr("Accepted ID types have not been configured and approved (OQ-13), so identification cannot be recorded yet.")}</Alert>}
            {idents.fields.length === 0 && idTypes.length > 0 && <p className="text-sm text-muted-foreground">{tr("No identification added")}{req("identification") && " — required by policy"}.</p>}
            {idents.fields.map((f, i) => (
              <div key={f.id} className="mb-3 grid gap-3 rounded-lg border p-3 sm:grid-cols-3">
                <Field label={tr("Type")} required><NativeSelect {...register(`identifications.${i}.id_type`)}>{idTypes.map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
                <Field label={tr("Number")} required error={errors.identifications?.[i]?.id_number?.message}><Input autoComplete="off" {...register(`identifications.${i}.id_number`)} /></Field>
                <Field label={tr("Issuer")}><Input {...register(`identifications.${i}.issuer`)} /></Field>
                <Field label={tr("Issue date")}><Input type="date" {...register(`identifications.${i}.issue_date`)} /></Field>
                <Field label={tr("Expiry date")}><Input type="date" {...register(`identifications.${i}.expiry_date`)} /></Field>
                <div className="flex items-end justify-between gap-2">
                  {can("customer.id.view") ? <label className="flex items-center gap-2 text-sm"><input type="checkbox" {...register(`identifications.${i}.verified`)} /> {tr("Verified (original sighted)")}</label> : <span />}
                  <Button type="button" size="icon" variant="ghost" onClick={() => idents.remove(i)} aria-label={tr("Remove ID")}><Trash2 /></Button>
                </div>
                {can("customer.id.view") && <Field label={tr("Verification method")}><Input placeholder={tr("e.g. Original sighted")} {...register(`identifications.${i}.verification_method`)} /></Field>}
              </div>))}
          </Section>
        </div>
        <div className="space-y-4">
          <Section title={tr("Contacts")} description={tr("Exactly one primary phone is required.")}
            actions={<Button type="button" size="sm" variant="outline" aria-label={tr("Add contact")} onClick={() => contacts.append({ type: "PHONE", value: "", is_primary: false, consent_sms: false, consent_email: false })}><Plus /></Button>}>
            {contacts.fields.map((f, i) => (
              <div key={f.id} className="mb-3 space-y-2 rounded-lg border p-3">
                <div className="flex gap-2">
                  <NativeSelect className="w-28" {...register(`contacts.${i}.type`)} aria-label={tr("Contact type")}>{["MOBILE", "PHONE", "EMAIL", "OTHER"].map((t) => <option key={t}>{t}</option>)}</NativeSelect>
                  <Input {...register(`contacts.${i}.value`)} aria-invalid={!!errors.contacts?.[i]?.value} aria-label={tr("Contact value")} />
                  {i > 0 && <Button type="button" size="icon" variant="ghost" onClick={() => contacts.remove(i)} aria-label={tr("Remove contact")}><Trash2 /></Button>}
                </div>
                <div className="flex gap-4 text-xs">
                  <label className="flex items-center gap-1.5"><input type="checkbox" {...register(`contacts.${i}.is_primary`)} /> {tr("Primary")}</label>
                  <label className="flex items-center gap-1.5"><input type="checkbox" {...register(`contacts.${i}.consent_sms`)} /> {tr("SMS consent")}</label>
                  <label className="flex items-center gap-1.5"><input type="checkbox" {...register(`contacts.${i}.consent_email`)} /> {tr("Email consent")}</label>
                </div>
              </div>))}
          </Section>
          {dups && (
            <Card className="border-warning/50 p-4">
              <p className="font-semibold">{dups.match === "id" ? "Identification already exists" : "Possible duplicate"}</p>
              <p className="mt-1 text-sm text-muted-foreground">{dups.detail}</p>
              <ul className="my-2 space-y-1 text-sm">{dups.list.map((d) => <li key={d.id}><a className="text-primary underline" href={`/customers/${d.id}`} target="_blank" rel="noreferrer">{d.customer_number} · {d.full_name_en}</a> ({d.status})</li>)}</ul>
              {dups.match === "id" && !can("customer.override.approve")
                ? <Alert tone="danger">{tr("A manager must override an exact ID match (BR-CUS-004).")}</Alert>
                : <Field label={dups.match === "id" ? "Manager override reason" : "Confirm this is a different person — reason"} required><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>}
            </Card>)}
          <Card className="p-4"><Button className="w-full" disabled={isSubmitting || (!!dups && reason.trim().length < 3)}>{isSubmitting && <Loader2 className="animate-spin" />} {tr("Register customer")}</Button></Card>
        </div>
      </form>
    </>
  );
}
