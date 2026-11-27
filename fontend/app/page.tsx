"use client";
import {Button} from "@/components/ui/button";
import {Input,Textarea,NativeSelect} from "@/components/ui/input";
import {Table as UiTable,TableHeader,TableBody,TableRow,TableHead,TableCell} from "@/components/ui/table";
import {Card} from "@/components/ui/card";
import {Badge} from "@/components/ui/badge";
import { useEffect, useState, FormEvent } from "react";

import {HeaderTools} from "@/components/header-tools";
import {AppearanceMenu} from "@/components/appearance-menu";
import {WorkspaceIcon} from "@/components/workspace-icon";
import {FinancialCharts} from "./dashboard";
import {InventoryPanel} from "./inventory";
import {ReportCenter} from "./reports";
import {api, type Row} from "./client";
import { ContractWizard, RecordSelect, DetailPanel, DialogFrame } from "./workspace";
type Field = { key: string; label: string; type?: string; options?: string[] };
type Screen = { title: string; endpoint: string; icon: string; columns: string[]; fields?: Field[] };
const field = (key: string, label: string, type = "text", options?: string[]): Field => ({ key, label, type, options });
const screens: Screen[] = [
  { title: "Dashboard", endpoint: "dashboard", icon: "▦", columns: [] },
  { title: "Customers", endpoint: "customers", icon: "◎", columns: ["id", "name", "phone", "status"], fields: [field("name","Full name"),field("phone","Phone")] },
  { title: "Pawn items", endpoint: "items", icon: "◇", columns: ["id","customer_id","name","category","assessed_value","status","location"], fields: [field("customer_id","Customer ID","number"),field("name","Item name"),field("category","Category"),field("description","Description"),field("assessed_value","Assessed value","number")] },
  { title: "Contracts", endpoint: "contracts", icon: "▤", columns: ["id","customer_id","item_id","principal","currency","status","maturity_date","maturity_condition"], fields: [field("customer_id","Customer ID","number"),field("item_id","Item ID","number"),field("product_id","Approved product ID","number"),field("principal","Principal","number")] },
  { title: "Payments", endpoint: "payments", icon: "↙", columns: ["id","contract_id","amount","method","business_date","status","refund_due"] },
  { title: "Cashier", endpoint: "cashier-sessions", icon: "▣", columns: ["id","user_id","currency","opening_amount","counted_amount","status"], fields: [field("currency","Currency","select",["USD","KHR"]),field("opening_amount","Opening float","number")] },
  { title: "Loan products", endpoint: "loan-products", icon: "⚙", columns: ["id","name","currency","annual_rate","max_ltv","term_days","fee","status"], fields: [field("name","Product name"),field("currency","Currency","select",["USD","KHR"]),field("annual_rate","Annual rate (fraction, e.g. 0.12)","number"),field("max_ltv","Maximum LTV (fraction)","number"),field("term_days","Term in days","number"),field("fee","Fixed fee","number")] },
  { title: "Lifecycle policies", endpoint: "lifecycle-policies", icon: "⚙", columns: ["id","product_id","grace_days","renewal_enabled","max_renewals","forfeiture_enabled","minimum_notice_days","status"], fields: [field("product_id","Product ID","number"),field("grace_days","Grace days","number"),field("renewal_enabled","Allow renewal","select",["true","false"]),field("max_renewals","Maximum renewals","number"),field("forfeiture_enabled","Allow forfeiture","select",["false","true"]),field("minimum_notice_days","Minimum notice days","number")] },
  { title: "Approvals", endpoint: "approval-requests", icon: "✓", columns: ["id","kind","entity_id","requester_id","reason","status"] },
  { title: "Report catalogue", endpoint: "report-catalog", icon: "", columns: [] },
  { title: "Financial summary", endpoint: "reports/financial", icon: "▥", columns: ["currency","disbursed","outstanding_principal","payments","refunds"] },
  { title: "Staff", endpoint: "users", icon: "♙", columns: ["id","username","role","active"], fields: [field("username","Username"),field("password","Password","password"),field("role","Role","select",["MANAGER","LOAN_OFFICER","CASHIER","CUSTODIAN","ACCOUNTANT","AUDITOR"])] },
  { title: "Work queue", endpoint: "work-queue", icon: "✓", columns: ["task","record"] },
  { title: "Documents", endpoint: "documents", icon: "▤", columns: ["number","contract_id","kind","template_version","issued_by","created_at"] },
  { title: "Inventory counts", endpoint:"inventory-counts",icon:"",columns:["id","location","status","created_by","created_at","closed_by"],fields:[field("location","Storage location")] },
  { title: "Print templates", endpoint: "print-templates", icon:"", columns:["id","kind","shop_name","owner_text","status"],fields:[field("kind","Document type","select",["CONTRACT","TICKET","RECEIPT","RENEWAL","RELEASE"]),field("shop_name","Shop name"),field("owner_text","Owner-supplied terms","textarea")] },
  { title: "Collections", endpoint:"collections",icon:"",columns:["id","customer","phone","currency","maturity_date","grace_end","status","days_overdue","payoff","last_notice"] },
  { title: "Audit trail", endpoint: "audit-logs", icon: "◷", columns: ["id","user_id","action","entity","entity_id","created_at"] },
];
const createLabels:Record<string,string>={"inventory-counts":"Start inventory count","print-templates":"Draft template",customers:"Register customer",items:"Register item",contracts:"New contract","cashier-sessions":"Open session","loan-products":"New loan product","lifecycle-policies":"New policy",users:"Add staff"};
const viewRoles: Record<string, string[]> = {
  collections:["MANAGER","LOAN_OFFICER","AUDITOR"],
  "report-catalog": ["AUDITOR","CASHIER","CUSTODIAN","ACCOUNTANT","LOAN_OFFICER","MANAGER"],
  "inventory-counts":["CUSTODIAN","MANAGER","AUDITOR"],
  "print-templates":["MANAGER"],
  "approval-requests": ["MANAGER","AUDITOR","CASHIER"],
  "reports/financial": ["MANAGER","ACCOUNTANT","AUDITOR"],
  "users": ["MANAGER"], "audit-logs": ["MANAGER","AUDITOR"],
};
const createRoles: Record<string, string[]> = {
  "inventory-counts":["CUSTODIAN"],"print-templates":["MANAGER"],customers: ["MANAGER","LOAN_OFFICER"], items: ["MANAGER","LOAN_OFFICER"],
  contracts: ["MANAGER","LOAN_OFFICER"], "loan-products": ["MANAGER"],
  "lifecycle-policies": ["MANAGER"], "cashier-sessions": ["CASHIER"], users: [],
};
const groups=[{name:"Operations",items:["dashboard","work-queue","customers","items","contracts","payments","collections","cashier-sessions"]},{name:"Custody and documents",items:["inventory-counts","documents"]},{name:"Reporting",items:["report-catalog","reports/financial"]},{name:"Administration",items:["approval-requests","loan-products","lifecycle-policies","print-templates","users","audit-logs"]}];
const label = (key: string) => key.replaceAll("_"," ").replace(/^./, c => c.toUpperCase());
const display = (value: unknown) => value === null || value === undefined ? "—" : String(value);
type Dialog = { title: string; path: string; fields: Field[]; key: string };

export default function Home() {
  const [user, setUser] = useState<{username:string;role:string} | null>(null);
  const [checking, setChecking] = useState(true);
  const [inventoryId,setInventoryId]=useState<number|null>(null);
  const [wizard,setWizard]=useState(false);
  const [detail,setDetail]=useState<{title:string;path:string}|null>(null);
  const [collapsed,setCollapsed]=useState(false);
  const [mobileOpen,setMobileOpen]=useState(false);
  const [statusFilter,setStatusFilter]=useState("");
  const [method,setMethod]=useState("CASH");
  const [loaded,setLoaded]=useState("");
  const [active, setActive] = useState(0);
  const [records, setRecords] = useState<Row[]>([]);
  const [overview, setOverview] = useState<Record<string, unknown>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<{path:string; entries:Row[]} | null>(null);
  const [focusRecord, setFocusRecord] = useState<number | null>(null);
  const [history, setHistory] = useState<Row[] | null>(null);
  const [quote, setQuote] = useState<Record<string, unknown> | null>(null);
  const screen = screens[active];
  const listPath = screen.endpoint + (focusRecord === null ? "" : "?record_id="+focusRecord);
  const canPost = user?.role === "OWNER" || user?.role === "CASHIER";
  const canHold = user?.role === "OWNER" || user?.role === "CUSTODIAN";
  const allowed = user?.role === "OWNER" || user?.role === "MANAGER";
  useEffect(() => { api("auth/me").then(setUser).catch(() => {}).finally(() => setChecking(false)); }, []);
  async function downloadReport(format: string) {
    try {
      const response = await fetch("/api/reports/financial/export?format=" + format);
      if (!response.ok) throw new Error("Report download failed");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url; link.download = "financial-summary." + format; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError((e as Error).message); }
  }
  function clearSession() { setInventoryId(null);setWizard(false);setDetail(null);setLoaded("");setStatusFilter("");setUser(null);setOverview({});setRecords([]);setFiles(null);setHistory(null);setDialog(null);setQuote(null);setFocusRecord(null);setActive(0);setSearch("");setError("");setNotice(""); }
  function refresh() {
    if (!user) return;
    setError("");
    api(listPath).then(result => {setLoaded(listPath); if(active===0)setOverview(result);else setRecords(result);}).catch(e=>setError(e.message));
  }
  useEffect(() => {
    if (!user || screen.endpoint==="report-catalog") return;
    let live = true;
    api(listPath).then(result => { if (live) { setLoaded(listPath); if (active === 0) setOverview(result); else setRecords(result); } }).catch(e => { if (live) {setError(e.message);setLoaded(listPath);} });
    return () => { live = false; };
  }, [active, user, listPath, screen.endpoint]);
  function open(title: string, path: string, fields: Field[] = []) { setMethod("CASH");setDialog({title,path,fields,key:crypto.randomUUID()}); setError(""); setNotice(""); }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!dialog) return;
    setBusy(true); setError("");
    const data = Object.fromEntries(Object.entries(Object.fromEntries(new FormData(e.currentTarget))).filter(([,v]) => v !== ""));
    try { await api(dialog.path,data,dialog.key); if(dialog.path==="auth/password/change"){clearSession();return;}setDialog(null); setNotice("Operation completed."); refresh(); }
    catch(e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError("");
    try { setUser(await api("auth/login",Object.fromEntries(new FormData(e.currentTarget)))); }
    catch(e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const posting = [field("method","Payment method","select",["CASH","BANK","WALLET"]),field("cashier_session_id","Cash session","number"),field("reference","Reference (non-cash)")];
  function actions(row: Row) {
    const id=row.id, endpoint=screen.endpoint,path=endpoint+"/"+id;
    const officer=allowed||user?.role==="LOAN_OFFICER";
    const owner=user?.role==="OWNER";
    const action=(title:string,suffix:string,fields:Field[]=[])=>open(title,path+suffix,fields);
    return <div className="actions">
      {["loan-products","lifecycle-policies","print-templates"].includes(endpoint)&&row.status==="DRAFT"&&allowed&&<Button onClick={()=>action("Approve draft","/approve")}>Approve</Button>}
      {["customers","items"].includes(endpoint)&&officer&&<Button onClick={async()=>{try{const listPath="attachments/"+path;setFiles({path:listPath,entries:await api(listPath)});setError("");}catch(e){setError((e as Error).message);}}}>Files</Button>}
      {endpoint==="work-queue"&&<Button onClick={()=>{const dest=screens.findIndex(s=>s.endpoint===row.screen);if(dest>=0){setStatusFilter("");setFocusRecord(Number(row.record));setRecords([]);setSearch("");setError("");setNotice("");setActive(dest);}}}>Open record</Button>}
      {endpoint==="users"&&owner&&row.role!=="OWNER"&&row.active&&<><Button onClick={()=>action("Change staff role","/role",[field("role","New role","select",["MANAGER","LOAN_OFFICER","CASHIER","CUSTODIAN","ACCOUNTANT","AUDITOR"]),field("reason","Reason")])}>Change role</Button><Button onClick={()=>action("Deactivate staff account","/deactivate",[field("reason","Reason")])}>Deactivate</Button></>}
      {endpoint==="users"&&owner&&!row.active&&<Button onClick={()=>action("Reactivate account","/reactivate",[field("reason","Reason")])}>Reactivate</Button>}
      {endpoint==="customers"&&officer&&<Button onClick={()=>action("Verify identification","/identifications",[field("id_type","Identification type"),field("number","Identification number","password"),field("issuer","Issuing authority"),field("expiry","Expiry date","date")])}>Verify ID</Button>}
      {endpoint==="customers"&&allowed&&<Button onClick={()=>action("Change customer status","/status",[field("status","Customer status","select",["ACTIVE","RESTRICTED","BLOCKED","INACTIVE","DECEASED"]),field("reason","Reason")])}>Status</Button>}
      {endpoint==="customers"&&<Button onClick={()=>setDetail({title:"Customer profile",path:path+"/profile"})}>Profile</Button>}
      {endpoint==="items"&&row.status==="DRAFT"&&officer&&<Button onClick={()=>action("Record appraisal","/appraisal",[field("condition","Condition"),field("serial_number","Serial number (optional)"),...(/gold|jewel|silver/i.test(String(row.category))?[field("weight","Weight with unit"),field("purity","Purity or karat")]:[field("brand","Brand"),field("model","Model")])])}>Appraise</Button>}
      {endpoint==="collections"&&<><Button onClick={()=>setDetail({title:"Contract details",path:"contracts/"+id+"/detail"})}>Details</Button>{officer&&<Button onClick={()=>open("Record delivered notice","contracts/"+id+"/notices",[field("channel","Channel","select",["PHONE","SMS","LETTER","EMAIL","IN_PERSON"]),field("reference","Delivery evidence")])}>Record notice</Button>}{allowed&&row.status==="OVERDUE"&&<Button onClick={()=>open("Request forfeiture review","contracts/"+id+"/forfeiture-review",[field("reason","Legal review reference and reason")])}>Review forfeiture</Button>}</>}
      {endpoint==="cashier-sessions"&&["OWNER","MANAGER","ACCOUNTANT","AUDITOR","CASHIER"].includes(user?.role||"")&&<Button onClick={()=>setDetail({title:"Cash reconciliation",path:path+"/reconciliation"})}>Reconcile</Button>}
      {endpoint==="inventory-counts"&&<Button onClick={()=>setInventoryId(Number(id))}>Open count</Button>}
      {endpoint==="documents"&&<a href={"/api/documents/"+id+"/pdf"} target="_blank" rel="noopener noreferrer">Open PDF</a>}
      {endpoint==="payments"&&<Button onClick={()=>setDetail({title:"Payment details",path:path+"/detail"})}>Details</Button>}
      {endpoint==="payments"&&row.can_request_reversal&&(allowed||canPost)&&<Button onClick={()=>action("Request payment reversal","/reversal-requests",[field("reason","Reason for reversal")])}>Request reversal</Button>}
      {endpoint==="payments"&&Number(row.refund_due)>0&&canPost&&<Button onClick={()=>action("Request refund","/refund-requests",[field("reason","Reason for refund")])}>Request refund</Button>}
      {endpoint==="approval-requests"&&row.kind==="REFUND"&&row.status==="APPROVED"&&canPost&&<Button onClick={()=>action("Pay approved refund","/refund",posting)}>Pay refund</Button>}
      {endpoint==="approval-requests"&&row.status==="PENDING"&&allowed&&<><Button onClick={()=>action("Approve request","/approve")}>Approve</Button><Button onClick={()=>action("Reject request","/reject",[field("reason","Reason")])}>Reject</Button></>}
      {endpoint==="contracts"&&<>
        <Button onClick={()=>setDetail({title:"Contract details",path:path+"/detail"})}>Details</Button>
        <Button onClick={()=>api(path+"/quote").then(setQuote).catch(e=>setError(e.message))}>Quote</Button>
        {row.status==="DRAFT"&&allowed&&<Button onClick={()=>action("Approve contract","/submit")}>Approve</Button>}
        {row.status==="APPROVED"&&canPost&&<Button onClick={()=>action("Activate and disburse","/activate",posting)}>Activate</Button>}
        {row.status==="ACTIVE"&&canPost&&<Button onClick={()=>action("Record repayment","/payments",[field("amount","Payment amount","number"),...posting])}>Repay</Button>}
        {row.status==="ACTIVE"&&<><Button onClick={()=>api(path+"/renewal-quote").then(result=>setNotice("Renewal amount: "+result.amount+" "+result.currency+" | New maturity: "+result.new_maturity)).catch(e=>setError(e.message))}>Renewal quote</Button>{canPost&&<Button onClick={()=>action("Renew contract","/renewals",[field("amount","Exact renewal amount","number"),...posting])}>Renew</Button>}{officer&&<Button onClick={()=>action("Record delivered notice","/notices",[field("channel","Channel"),field("reference","Delivery evidence")])}>Notice</Button>}{allowed&&<Button onClick={()=>action("Request forfeiture review","/forfeiture-review",[field("reason","Legal review reference and reason")])}>Review forfeiture</Button>}</>}
        {row.status==="FORFEITED"&&allowed&&<><Button onClick={()=>action("Request disposal","/disposal-request",[field("reason","Reason"),field("minimum_price","Minimum price","number")])}>Request disposal</Button><Button onClick={()=>action("Record disposal","/disposals",[field("proceeds","Proceeds","number"),field("reference","Payment reference")])}>Dispose</Button></>}
        {row.status==="REDEMPTION_PAID"&&canHold&&<Button onClick={()=>action("Release collateral","/release",[field("recipient_name","Recipient name"),field("ticket_number","Pawn ticket number")])}>Release</Button>}
      </>}
      {endpoint==="items"&&<Button onClick={()=>api(path+"/history").then(setHistory).catch(e=>setError(e.message))}>History</Button>}
      {endpoint==="items"&&row.status==="IN_CUSTODY"&&canHold&&<Button onClick={()=>action("Transfer item","/movements",[field("location","Destination location"),field("reason","Reason for transfer")])}>Transfer</Button>}
      {endpoint==="items"&&row.status==="INTAKE_PENDING"&&canHold&&<Button onClick={()=>action("Confirm custody intake","/intake",[field("location","Storage location")])}>Intake</Button>}
      {endpoint==="cashier-sessions"&&row.status==="OPEN"&&canPost&&<Button onClick={()=>action("Close cash session","/close",[field("counted_amount","Counted cash","number"),field("reason","Reason for discrepancy (if any)","textarea")])}>Close</Button>}
    </div>;
  }
  if (checking) return <main className="login"><div className="login-card">Loading workspace...</div></main>;
  if (!user) return <main className="login"><div className="login-shell"><section className="login-visual"><div className="flex items-center gap-3"><div className="brand-mark">PS</div><div><strong className="text-lg tracking-tight">PSMS-BMS</strong><div className="text-xs text-slate-300">Pawn management system</div></div></div><div className="vault-art" aria-hidden="true"><div className="vault-door"><div className="vault-dial"/></div></div><div className="login-caption"><h2>Pawn shop operations</h2><p>Contracts, payments and collateral management.</p></div></section><section className="login-card"><div className="brand-mark md:hidden">PS</div><h1>Sign in</h1><p className="mt-2">Access your pawn shop workspace.</p><form onSubmit={login}><label>Username<Input name="username" autoComplete="username" placeholder="Enter your username" required /></label><label>Password<Input name="password" type="password" autoComplete="current-password" placeholder="Enter your password" required /></label>{error&&<div className="error" role="alert">{error}</div>}<Button className="primary mt-1 w-full" disabled={busy}>{busy?"Signing in...":"Sign in"}</Button></form></section></div></main>;
  const shown = records.filter(row => focusRecord === null || row.id === focusRecord).filter(row=>!statusFilter || row.status===statusFilter || row.maturity_condition===statusFilter).filter(row => Object.values(row).some(value => display(value).toLowerCase().includes(search.toLowerCase())));
  const visibleScreens=screens.filter(s=>user.role==="OWNER" || !viewRoles[s.endpoint] || viewRoles[s.endpoint].includes(user.role));
  function navigate(i:number) {
    setMobileOpen(false);
    if(i===active && focusRecord===null)return;
    setLoaded("");setStatusFilter("");setFocusRecord(null);setActive(i);setRecords([]);setSearch("");setError("");setNotice("");
  }
  const activeCount=typeof overview.active_contracts==="number"?overview.active_contracts:null;
  const overdue=typeof overview.overdue==="number"?overview.overdue:null;
  const currentMetrics=[
    ["Registered customers",overview.customers],["Active contracts",activeCount],["Items in custody",overview.in_custody],
    ["Overdue contracts",overdue],["Active and not overdue",activeCount!==null && overdue!==null?activeCount-overdue:null],
    ["Overdue share",activeCount!==null && overdue!==null?(activeCount?(100*overdue/activeCount).toFixed(1)+"%":"—"):null]
  ] as const;
  return <div className={"shell"+(collapsed?" compact":"")+(mobileOpen?" mobile-open":"")}>
    <aside id="workspace-navigation"><div className="brand"><div className="brand-mark">PS</div><div><strong>PSMS-BMS</strong><small>Pawn management</small></div></div>
      <nav aria-label="Main navigation">{groups.filter(group=>group.items.some(endpoint=>!viewRoles[endpoint] || user.role==="OWNER" || viewRoles[endpoint].includes(user.role))).map(group=><section key={group.name} className="nav-group"><h2>{group.name}</h2>{group.items.map(endpoint=>{const i=screens.findIndex(s=>s.endpoint===endpoint),s=screens[i];if(!s)return null;return  (!viewRoles[s.endpoint] || user.role === "OWNER" || viewRoles[s.endpoint].includes(user.role)) && <Button key={s.endpoint} title={s.title} aria-label={s.title} aria-current={i===active?"page":undefined} className={i===active ? "nav selected":"nav"} onClick={()=>navigate(i)}><span className="nav-icon" aria-hidden="true"><WorkspaceIcon name={s.endpoint}/></span><b>{s.title}</b></Button>;})}</section>)}</nav>
    </aside>
    <main className="content"><header><div className="crumb"><Button className="desktop-menu" aria-label="Toggle sidebar" aria-controls="workspace-navigation" aria-expanded={!collapsed} onClick={()=>setCollapsed(!collapsed)}><WorkspaceIcon name="menu"/></Button><Button className="mobile-menu" aria-label="Toggle navigation" aria-controls="workspace-navigation" aria-expanded={mobileOpen} onClick={()=>setMobileOpen(!mobileOpen)}><WorkspaceIcon name="menu"/></Button><span className="branch-scope">Branch workspace</span></div>
      <div className="page-switch"><WorkspaceIcon name="dashboard"/><select aria-label="Go to workspace page" value={active} onChange={e=>navigate(Number(e.target.value))}>{visibleScreens.map(s=><option key={s.endpoint} value={screens.indexOf(s)}>{s.title}</option>)}</select></div>
      <HeaderTools onNavigate={(endpoint,id)=>{
        const i=screens.findIndex(s=>s.endpoint===endpoint);
        if(i<0)return;
        navigate(i);setSearch("");setStatusFilter("");setFocusRecord(id??null);
      }}/><AppearanceMenu/><details className="account-menu"><summary><span className="avatar">{user.username[0].toUpperCase()}</span><span><strong>{user.username}</strong><small>{label(user.role.toLowerCase())}</small></span><span aria-hidden="true">⌄</span></summary><div><Button onClick={()=>open("Change password","auth/password/change",[field("current_password","Current password","password"),field("new_password","New password (12 or more characters)","password")])}><WorkspaceIcon name="key"/>Change password</Button><Button onClick={()=>api("auth/logout",{}).then(clearSession).catch(e=>setError(e.message))}><WorkspaceIcon name="logout"/>Sign out</Button></div></details></header><section className="heading"><div><p className="section-path">{groups.find(group=>group.items.includes(screen.endpoint))?.name} / {screen.title}</p><h1>{screen.title}</h1></div>{active===0 && (user.role==="OWNER" || createRoles.contracts.includes(user.role)) && <Button className="overview-action" onClick={()=>setWizard(true)}><WorkspaceIcon name="plus"/>New contract</Button>}{screen.fields && (user.role === "OWNER" || createRoles[screen.endpoint]?.includes(user.role)) && <Button className="primary" onClick={()=>screen.endpoint==="contracts"?setWizard(true):open(createLabels[screen.endpoint],screen.endpoint,screen.fields)}>{createLabels[screen.endpoint]}</Button>}</section>
    {error && !dialog && <div className="error" role="alert">{error}</div>}{notice && <div className="notice" role="status">{notice}</div>}
    {active===0 ? <><div className="metrics">{currentMetrics.map(([title,value])=><Card key={title}><div className="metric-top">{title}</div><strong>{display(value)}</strong></Card>)}</div>{["OWNER","MANAGER","ACCOUNTANT","AUDITOR"].includes(user.role)&&<FinancialCharts/>}<section className="panel"><div className="panel-title"><h2>Recent contracts</h2><Button onClick={()=>{setStatusFilter("");setFocusRecord(null);setActive(3);}}>View contracts</Button></div><Table rows={(overview.contracts || []) as Row[]} columns={screens[3].columns}/></section></> :
    screen.endpoint==="report-catalog"?<ReportCenter/>:<section className="panel"><div className="panel-title"><h2>{screen.title} <span className="count">{records.length}</span></h2>{focusRecord !== null && <Button onClick={()=>setFocusRecord(null)}>Show all records</Button>}{screen.columns.includes("status") && <NativeSelect className="filter-select" aria-label="Filter by status" value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="">All statuses</option>{Array.from(new Set(records.flatMap(r=>[r.status,r.maturity_condition]).filter(Boolean).map(String))).sort().map(v=><option key={v}>{v}</option>)}</NativeSelect>}<Input className="search" placeholder="Search records…" aria-label="Search records" value={search} onChange={e=>setSearch(e.target.value)}/>{screen.endpoint === "reports/financial" && <><Button onClick={()=>downloadReport("xlsx")}>Excel</Button><Button onClick={()=>downloadReport("pdf")}>PDF</Button></>}<Button onClick={refresh}>Refresh</Button></div>{loaded!==listPath?<p className="empty" role="status">Loading records…</p>:<Table key={listPath+search+statusFilter} rows={shown} columns={screen.columns} actions={actions}/>}</section>}
    </main>
    {inventoryId!==null && <InventoryPanel id={inventoryId} role={user.role} close={()=>setInventoryId(null)} changed={refresh}/>}
    {wizard && <ContractWizard close={()=>setWizard(false)} saved={id=>{setWizard(false);setNotice("Contract #"+id+" saved as a draft.");refresh();}}/>}
    {detail && <DetailPanel {...detail} close={()=>setDetail(null)}/>}
    {dialog && <DialogFrame title={dialog.title} close={()=>{if(!busy)setDialog(null);}}><form onSubmit={submit}>
      {dialog.fields.map(f=>{
        if(f.key==="customer_id")return <RecordSelect key={f.key} name={f.key} label="Customer" path="customers" searchable/>;
        if(f.key==="product_id")return <RecordSelect key={f.key} name={f.key} label="Loan product" path="loan-products"/>;
        if(f.key==="cashier_session_id")return method==="CASH"?<RecordSelect key={f.key} name={f.key} label="Open cash drawer" path="cashier-sessions?mine=true" filter={r=>r.status==="OPEN"} describe={r=>r.currency+" drawer #"+r.id+" · opening "+r.opening_amount}/>:null;
        if(f.key==="reference" && method==="CASH" && dialog.fields.some(f=>f.key==="method"))return null;
        return <label key={f.key}>{f.label}{f.type==="textarea"?<Textarea name={f.key} rows={5} maxLength={4000} required={f.key!=="reason" || !dialog.path.endsWith("/close")}/>:f.options?<NativeSelect name={f.key} onChange={f.key==="method"?e=>setMethod(e.target.value):undefined}>{f.options.map(v=><option key={v}>{v}</option>)}</NativeSelect>:<Input name={f.key} type={f.type} step={f.type==="number"?"any":undefined} required={!(["description","serial_number","brand","model"].includes(f.key))}/>}</label>;
      })}{error&&<p role="alert" className="error">{error}</p>}<div className="modal-actions"><Button type="button" disabled={busy} onClick={()=>setDialog(null)}>Cancel</Button><Button className="primary" disabled={busy}>{busy?"Saving…":"Confirm"}</Button></div></form></DialogFrame>}
    {files && <div className="overlay"><section className="modal" role="dialog" aria-label="Private files"><div className="panel-title"><h2>Private files</h2><Button onClick={()=>setFiles(null)}>Close</Button></div>
    <form onSubmit={async e=>{e.preventDefault(); const file=new FormData(e.currentTarget).get("file"); if(!(file instanceof File)) return; setBusy(true); setError(""); try { if(file.size>10485760) throw new Error("File exceeds 10 MiB"); const response=await fetch("/api/"+files.path,{method:"POST",headers:{"Content-Type":file.type,"X-PSMS-Request":"1"},body:file}); if(!response.ok) throw new Error((await response.json()).detail); setFiles({...files,entries:await api(files.path)}); } catch(e){setError((e as Error).message);} finally{setBusy(false);} }}>
    <label>{files.path.includes("/items/")?"Item photograph":"Customer document"}<Input name="file" type="file" required accept={files.path.includes("/items/")?"image/png,image/jpeg":"image/png,image/jpeg,application/pdf"}/></label><Button disabled={busy}>Upload</Button></form>
    {error && <p role="alert">{error}</p>}<Table rows={files.entries} columns={["id","type","bytes","created_at"]} actions={row=><a download href={"/api/attachments/"+row.id}>Download</a>}/></section></div>}
    {history && <div className="overlay"><section className="modal" role="dialog" aria-label="Custody history"><div className="panel-title"><h2>Custody history</h2><Button onClick={()=>setHistory(null)}>Close</Button></div><Table rows={history} columns={["action","created_at","user_id","previous_location","location"]}/></section></div>}
    {quote && <div className="overlay"><section className="modal"><div className="panel-title"><h2>Payoff quote</h2><Button onClick={()=>setQuote(null)}>✕</Button></div>{Object.entries(quote.balances as Row).map(([k,v])=><p className="quote-row" key={k}>{label(k.toLowerCase())}<strong>{display(v)}</strong></p>)}<p className="quote-row total">Total payoff<strong>{display(quote.currency)} {display(quote.payoff)}</strong></p></section></div>}
  </div>;
}
function Table({rows,columns,actions}:{rows:Row[];columns:string[];actions?:(row:Row)=>React.ReactNode}) {
  const [page,setPage]=useState(0);
  const [sort,setSort]=useState({key:"",asc:true});
  const pages=Math.max(1,Math.ceil(rows.length/12));
  const current=Math.min(page,pages-1);
  const ordered=sort.key?[...rows].sort((a,b)=>String(a[sort.key]??"").localeCompare(String(b[sort.key]??""),undefined,{numeric:true})*(sort.asc?1:-1)):rows;
  return <><div className="table-scroll"><UiTable><TableHeader><TableRow>{columns.map(c=><TableHead key={c} aria-sort={sort.key===c?(sort.asc?"ascending":"descending"):"none"}><Button className="sort" onClick={()=>{setSort({key:c,asc:sort.key!==c || !sort.asc});setPage(0);}}>{label(c)} {sort.key===c?(sort.asc?"↑":"↓"):""}</Button></TableHead>)}{actions&&<TableHead>Actions</TableHead>}</TableRow></TableHeader><TableBody>{rows.length===0?<TableRow><TableCell colSpan={columns.length+(actions?1:0)} className="empty">No records to display.</TableCell></TableRow>:ordered.slice(current*12,(current+1)*12).map((row,i)=><TableRow key={String(row.id||i)}>{columns.map(c=><TableCell key={c}>{(c==="status" || c==="maturity_condition")?<Badge className={String(row[c]).toLowerCase()}>{display(row[c]).replaceAll("_"," ")}</Badge>:display(row[c])}</TableCell>)}{actions&&<TableCell>{actions(row)}</TableCell>}</TableRow>)}</TableBody></UiTable></div>{pages>1&&<div className="pager"><Button disabled={!current} onClick={()=>setPage(current-1)}>Previous</Button><span>Page {current+1} of {pages}</span><Button disabled={current===pages-1} onClick={()=>setPage(current+1)}>Next</Button></div>}</>;
}







