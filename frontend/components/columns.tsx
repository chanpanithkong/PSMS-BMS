"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Badge } from "@/components/ui/primitives";
import { Money, StatusBadge } from "@/components/common";
import type { ContractSummary } from "@/components/counter";

export const contractCols: ColumnDef<ContractSummary, unknown>[] = [
  { header: "Contract", cell: ({ row }) => row.original.contract_number ?? row.original.draft_number },
  { header: "Ticket", cell: ({ row }) => row.original.ticket_number ?? "—" },
  { header: "Customer", cell: ({ row }) => row.original.customer.full_name_en },
  { header: "Status", cell: ({ row }) => <span className="flex gap-1"><StatusBadge status={row.original.status} /><StatusBadge status={row.original.condition} /></span> },
  { header: "Maturity", cell: ({ row }) => row.original.maturity_date ?? "—" },
  { header: "Product", cell: ({ row }) => <span>{row.original.product.code} v{row.original.product.version}{row.original.product.is_illustrative && <Badge tone="warning" className="ml-1">{tr("Illustrative")}</Badge>}</span> },
  { header: "Principal", cell: ({ row }) => <Money value={row.original.principal} currency={row.original.currency} /> },
];

export interface ItemRow {
  id: string; item_number: string; description: string; serial_number: string | null; status: string; currency: string;
  assessed_value: string; market_value: string; category: { code: string; name: string };
  location: { code: string } | null; contract: { id: string; number: string; status: string } | null; intake_confirmed: boolean;
}

export const itemCols: ColumnDef<ItemRow, unknown>[] = [
  { header: "Item", accessorKey: "item_number" },
  { header: "Description", cell: ({ row }) => <span className="line-clamp-1">{row.original.description}</span> },
  { header: "Category", cell: ({ row }) => row.original.category.name },
  { header: "Serial", cell: ({ row }) => row.original.serial_number ?? "—" },
  { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
  { header: "Location", cell: ({ row }) => row.original.location?.code ?? (row.original.status === "IN_CUSTODY" && !row.original.intake_confirmed ? "Intake pending" : "—") },
  { header: "Contract", cell: ({ row }) => row.original.contract ? <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract.id}`}>{row.original.contract.number}</Link> : "—" },
  { header: "Collateral value", cell: ({ row }) => <Money value={row.original.assessed_value} currency={row.original.currency} /> },
];
