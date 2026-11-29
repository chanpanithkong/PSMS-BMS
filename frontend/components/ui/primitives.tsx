"use client";
import { t, t as tr } from "@/lib/i18n";
import * as React from "react";
import { Checkbox as CheckboxPrimitive, Dialog as DialogPrimitive, DropdownMenu as DM, Label as LabelPrimitive, Tabs as TabsPrimitive, Tooltip as TooltipPrimitive } from "radix-ui";
import { Check, X } from "lucide-react";
import { cn, label } from "@/lib/utils";

/* ------------------------------------------------------------------ form controls */

export function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input data-slot="input" className={cn(
    "flex h-9 w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-sm shadow-xs transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/20 focus-visible:outline-none disabled:opacity-50 aria-invalid:border-destructive aria-invalid:ring-destructive/20",
    className)} {...props} />;
}

export function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return <textarea data-slot="textarea" className={cn(
    "flex min-h-20 w-full rounded-md border border-input bg-card px-3 py-2 text-sm shadow-xs placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/20 focus-visible:outline-none aria-invalid:border-destructive",
    className)} {...props} />;
}

export function NativeSelect({ className, children, ...props }: React.ComponentProps<"select">) {
  return <select data-slot="select" className={cn(
    "flex h-9 w-full rounded-md border border-input bg-card px-2.5 text-sm shadow-xs focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/20 focus-visible:outline-none disabled:opacity-50 aria-invalid:border-destructive",
    className)} {...props}>{translateOptions(children)}</select>;
}

/** Option labels follow the interface language (FR-DOC-010). A bare code such as `IN_GRACE` keeps its value and is shown
 * through the same label as the status badges; plain text is looked up as it is. */
function translateOptions(children: React.ReactNode): React.ReactNode {
  return React.Children.map(children, (c) => {
    if (!React.isValidElement(c)) return c;
    const el = c as React.ReactElement<{ children?: React.ReactNode; value?: unknown }>;
    if (el.type === React.Fragment) return React.cloneElement(el, {}, translateOptions(el.props.children));
    if (el.type !== "option" || typeof el.props.children !== "string") return el;
    const text = el.props.children;
    const shown = /^[A-Z][A-Z0-9_]+$/.test(text) ? t(label(text)) : t(text);
    if (shown === text) return el;
    return React.cloneElement(el, { value: el.props.value ?? text }, shown);
  });
}

export function Label({ className, ...props }: React.ComponentProps<typeof LabelPrimitive.Root>) {
  return <LabelPrimitive.Root className={cn("text-sm leading-none font-medium select-none", className)} {...props} />;
}

export function Checkbox({ className, ...props }: React.ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root className={cn("peer size-4 shrink-0 rounded-[4px] border border-input bg-card shadow-xs data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=checked]:text-primary-foreground focus-visible:outline-2 focus-visible:outline-ring", className)} {...props}>
      <CheckboxPrimitive.Indicator className="grid place-content-center"><Check className="size-3.5" /></CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  );
}

/* ------------------------------------------------------------------ layout */

export function Card({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card" className={cn("rounded-xl border bg-card text-card-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.04)]", className)} {...props} />;
}
export function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex flex-wrap items-start justify-between gap-3 px-5 pt-5", className)} {...props} />;
}
export function CardTitle({ className, ...props }: React.ComponentProps<"h3">) {
  return <h3 className={cn("text-base leading-tight font-semibold", className)} {...props} />;
}
export function CardDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />;
}
export function CardContent({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("px-5 py-4", className)} {...props} />;
}
export function Separator({ className }: { className?: string }) {
  return <div role="separator" className={cn("h-px w-full bg-border", className)} />;
}
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} />;
}

const BADGE: Record<string, string> = {
  default: "bg-secondary text-secondary-foreground border-border",
  success: "bg-success-soft text-success border-success/20",
  warning: "bg-warning-soft text-warning border-warning/25",
  danger: "bg-danger-soft text-danger border-danger/20",
  info: "bg-info-soft text-info border-info/20",
  outline: "bg-transparent text-foreground border-border",
  primary: "bg-accent text-accent-foreground border-primary/20",
  gold: "bg-gold/15 text-gold-foreground border-gold/30",
};
export function Badge({ tone = "default", className, ...props }: React.ComponentProps<"span"> & { tone?: keyof typeof BADGE }) {
  return <span className={cn("inline-flex h-5 items-center gap-1 rounded-full border px-2 text-[11px] font-medium whitespace-nowrap", BADGE[tone], className)} {...props} />;
}

export function Alert({ tone = "info", title, children, className }: { tone?: "info" | "warning" | "danger" | "success"; title?: string; children?: React.ReactNode; className?: string }) {
  const tones = { info: "border-info/20 bg-info-soft/60 [--tone:var(--info)]", warning: "border-warning/25 bg-warning-soft/70 [--tone:var(--warning)]",
    danger: "border-danger/20 bg-danger-soft/70 [--tone:var(--danger)]", success: "border-success/20 bg-success-soft/70 [--tone:var(--success)]" };
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cn("relative overflow-hidden rounded-lg border py-3 pr-4 pl-5 text-sm before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-[var(--tone)]", tones[tone], className)}>
      {title && <p className="font-semibold text-[var(--tone)]">{t(title)}</p>}
      {children && <div className={cn(title && "mt-1", "text-foreground/80 [&_b]:text-foreground")}>{children}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ table */

export function Table({ className, ...props }: React.ComponentProps<"table">) {
  // A table that scrolls sideways must be reachable by keyboard (WCAG 2.1.1); tables that fit get no extra tab stop.
  const ref = React.useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = React.useState(false);
  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setScrolls(el.scrollWidth > el.clientWidth + 1);
    check();
    const ro = new ResizeObserver(check); ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return <div ref={ref} tabIndex={scrolls ? 0 : undefined} role={scrolls ? "region" : undefined} aria-label={scrolls ? t("Scrollable table") : undefined}
    className="relative w-full overflow-x-auto rounded-sm focus-visible:outline-2 focus-visible:outline-ring"><table className={cn("w-full caption-bottom text-sm", className)} {...props} /></div>;
}

/** Filter buttons that look like tabs but have no tab panels (pressed state instead of tab semantics). */
export function FilterTabs<T extends string>({ value, onChange, options, label, className }: {
  value: T; onChange: (v: T) => void; options: [T, React.ReactNode][]; label: string; className?: string;
}) {
  return <div role="group" aria-label={label} className={cn("inline-flex h-9 w-fit flex-wrap items-center rounded-lg bg-muted p-1 text-muted-foreground", className)}>
    {options.map(([v, l]) => <button key={v} type="button" aria-pressed={value === v} onClick={() => onChange(v)}
      className={cn("inline-flex cursor-pointer items-center gap-1.5 rounded-md px-3 py-1 text-sm font-medium whitespace-nowrap transition-colors", value === v && "bg-card text-foreground shadow-xs")}>{l}</button>)}
  </div>;
}
export const THead = (p: React.ComponentProps<"thead">) => <thead className="sticky top-0 z-[1] bg-muted/60 backdrop-blur [&_tr]:border-b" {...p} />;
export const TBody = (p: React.ComponentProps<"tbody">) => <tbody className="[&_tr:last-child]:border-0" {...p} />;
export const TR = ({ className, ...p }: React.ComponentProps<"tr">) => <tr className={cn("border-b transition-colors hover:bg-muted/40", className)} {...p} />;
export const TH = ({ className, ...p }: React.ComponentProps<"th">) => <th className={cn("h-10 px-4 text-left align-middle text-[11px] font-semibold tracking-wide whitespace-nowrap text-muted-foreground uppercase", className)} {...p} />;
export const TD = ({ className, ...p }: React.ComponentProps<"td">) => <td className={cn("px-4 py-3 align-middle", className)} {...p} />;

/* ------------------------------------------------------------------ dialog */

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

export function DialogContent({ className, children, title, description, wide, ...props }:
  React.ComponentProps<typeof DialogPrimitive.Content> & { title: string; description?: string; wide?: boolean }) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/40 data-[state=open]:animate-in data-[state=open]:fade-in-0" />
      <DialogPrimitive.Content className={cn("fixed top-1/2 left-1/2 z-50 grid max-h-[90vh] w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 gap-4 overflow-y-auto rounded-xl border bg-card p-6 shadow-lg data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95", wide ? "max-w-3xl" : "max-w-lg", className)} {...props}>
        <div>
          <DialogPrimitive.Title className="text-lg font-semibold">{t(title)}</DialogPrimitive.Title>
          {description ? <DialogPrimitive.Description className="mt-1 text-sm text-muted-foreground">{t(description)}</DialogPrimitive.Description>
            : <DialogPrimitive.Description className="sr-only">{title}</DialogPrimitive.Description>}
        </div>
        {children}
        <DialogPrimitive.Close className="absolute top-4 right-4 rounded-sm opacity-70 hover:opacity-100" aria-label={tr("Close")}><X className="size-4" /></DialogPrimitive.Close>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}

/* ------------------------------------------------------------------ tabs */

export function Tabs(props: React.ComponentProps<typeof TabsPrimitive.Root>) {
  return <TabsPrimitive.Root className={cn("flex flex-col gap-3", props.className)} {...props} />;
}
export function TabsList({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.List>) {
  return <TabsPrimitive.List className={cn("inline-flex h-9 w-fit flex-wrap items-center rounded-lg bg-muted p-1 text-muted-foreground", className)} {...props} />;
}
export function TabsTrigger({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return <TabsPrimitive.Trigger className={cn("inline-flex items-center gap-1.5 rounded-md px-3 py-1 text-sm font-medium whitespace-nowrap transition-colors data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-xs cursor-pointer", className)} {...props} />;
}
export const TabsContent = TabsPrimitive.Content;

/* ------------------------------------------------------------------ dropdown */

export const DropdownMenu = DM.Root;
export const DropdownMenuTrigger = DM.Trigger;
export function DropdownMenuContent({ className, ...props }: React.ComponentProps<typeof DM.Content>) {
  return <DM.Portal><DM.Content sideOffset={6} className={cn("z-50 min-w-48 rounded-lg border bg-popover p-1 text-popover-foreground shadow-md data-[state=open]:animate-in data-[state=open]:fade-in-0", className)} {...props} /></DM.Portal>;
}
export function DropdownMenuItem({ className, ...props }: React.ComponentProps<typeof DM.Item>) {
  return <DM.Item className={cn("relative flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm outline-none select-none focus:bg-accent [&_svg]:size-4", className)} {...props} />;
}
export const DropdownMenuLabel = ({ className, ...p }: React.ComponentProps<typeof DM.Label>) => <DM.Label className={cn("px-2 py-1.5 text-xs text-muted-foreground", className)} {...p} />;
export const DropdownMenuSeparator = () => <DM.Separator className="-mx-1 my-1 h-px bg-border" />;

/* ------------------------------------------------------------------ tooltip */

export const TooltipProvider = TooltipPrimitive.Provider;
export function Tip({ label, side = "right", children, disabled }: { label: string; side?: "right" | "top" | "bottom" | "left"; children: React.ReactNode; disabled?: boolean }) {
  if (disabled) return <>{children}</>;
  return (
    <TooltipPrimitive.Root delayDuration={150}>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal><TooltipPrimitive.Content side={side} sideOffset={8} className="z-50 rounded-md bg-foreground px-2 py-1 text-xs text-background shadow-md data-[state=delayed-open]:animate-in data-[state=delayed-open]:fade-in-0">{label}</TooltipPrimitive.Content></TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  );
}
