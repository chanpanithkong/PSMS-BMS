"use client";
import { useEffect, useState, FormEvent } from "react";

type Row = Record<string, string | number | boolean | null>;
type Field = { key: string; label: string; type?: string; options?: string[] };
type Screen = { title: string; endpoint: string; icon: string; columns: string[]; fields?: Field[] };
const field = (key: string, label: string, type = "text", options?: string[]): Field => ({ key, label, type, options });
const screens: Screen[] = [
  { title: "Overview", endpoint: "dashboard", icon: "▦", columns: [] },
  { title: "Customers", endpoint: "customers", icon: "◎", columns: ["id", "name", "phone", "status"], fields: [field("name","Full name"),field("phone","Phone")] },
  { title: "Pawn items", endpoint: "items", icon: "◇", columns: ["id","customer_id","name","category","assessed_value","status","location"], fields: [field("customer_id","Customer ID","number"),field("name","Item name"),field("category","Category"),field("description","Description"),field("assessed_value","Assessed value","number")] },
  { title: "Contracts", endpoint: "contracts", icon: "▤", columns: ["id","customer_id","item_id","principal","currency","status","maturity_date"], fields: [field("customer_id","Customer ID","number"),field("item_id","Item ID","number"),field("product_id","Approved product ID","number"),field("principal","Principal","number")] },
  { title: "Payments", endpoint: "payments", icon: "↙", columns: ["id","contract_id","amount","method","business_date"] },
  { title: "Cashier", endpoint: "cashier-sessions", icon: "▣", columns: ["id","user_id","currency","opening_amount","counted_amount","status"], fields: [field("currency","Currency","select",["USD","KHR"]),field("opening_amount","Opening float","number")] },
  { title: "Loan products", endpoint: "loan-products", icon: "⚙", columns: ["id","name","currency","annual_rate","max_ltv","term_days","fee","status"], fields: [field("name","Product name"),field("currency","Currency","select",["USD","KHR"]),field("annual_rate","Annual rate (fraction, e.g. 0.12)","number"),field("max_ltv","Maximum LTV (fraction)","number"),field("term_days","Term in days","number"),field("fee","Fixed fee","number")] },
  { title: "Lifecycle policies", endpoint: "lifecycle-policies", icon: "⚙", columns: ["id","product_id","grace_days","renewal_enabled","max_renewals","forfeiture_enabled","minimum_notice_days","status"], fields: [field("product_id","Product ID","number"),field("grace_days","Grace days","number"),field("renewal_enabled","Allow renewal","select",["true","false"]),field("max_renewals","Maximum renewals","number"),field("forfeiture_enabled","Allow forfeiture","select",["false","true"]),field("minimum_notice_days","Minimum notice days","number")] },
  { title: "Approvals", endpoint: "approval-requests", icon: "✓", columns: ["id","kind","entity_id","requester_id","reason","status"] },
  { title: "Financial reports", endpoint: "reports/financial", icon: "▥", columns: ["currency","disbursed","outstanding_principal","payments"] },
  { title: "Staff", endpoint: "users", icon: "♙", columns: ["id","username","role","active"], fields: [field("username","Username"),field("password","Password","password"),field("role","Role","select",["MANAGER","LOAN_OFFICER","CASHIER","CUSTODIAN","ACCOUNTANT","AUDITOR"])] },
  { title: "Audit trail", endpoint: "audit-logs", icon: "◷", columns: ["id","user_id","action","entity","entity_id","created_at"] },
];
const label = (key: string) => key.replaceAll("_"," ").replace(/^./, c => c.toUpperCase());
const display = (value: unknown) => value === null || value === undefined ? "—" : String(value);
async function api(path: string, data?: Record<string, unknown>, key?: string) {
  const response = await fetch("/api/" + path, { method: data ? "POST" : "GET", headers: { "Content-Type": "application/json", "X-PSMS-Request": "1", ...(key ? {"Idempotency-Key": key} : {}) }, body: data ? JSON.stringify(data) : undefined });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : JSON.stringify(result.detail));
  return result;
}
type Dialog = { title: string; path: string; fields: Field[]; key: string };

export default function Home() {
  const [user, setUser] = useState<{username:string;role:string} | null>(null);
  const [checking, setChecking] = useState(true);
  const [active, setActive] = useState(0);
  const [records, setRecords] = useState<Row[]>([]);
  const [overview, setOverview] = useState<Record<string, unknown>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [busy, setBusy] = useState(false);
  const [quote, setQuote] = useState<Record<string, unknown> | null>(null);
  const screen = screens[active];
  const allowed = user?.role === "OWNER" || user?.role === "MANAGER";
  useEffect(() => { api("auth/me").then(setUser).catch(() => {}).finally(() => setChecking(false)); }, []);
  function refresh() {
    if (!user) return;
    setError("");
    api(screen.endpoint).then(result => active === 0 ? setOverview(result) : setRecords(result)).catch(e => setError(e.message));
  }
  useEffect(() => {
    if (!user) return;
    let live = true;
    api(screen.endpoint).then(result => { if (live) { if (active === 0) setOverview(result); else setRecords(result); } }).catch(e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [active, user, screen.endpoint]);
  function open(title: string, path: string, fields: Field[] = []) { setDialog({title,path,fields,key:crypto.randomUUID()}); setError(""); setNotice(""); }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!dialog) return;
    setBusy(true); setError("");
    const values = Object.fromEntries(new FormData(e.currentTarget).entries());
    const data = Object.fromEntries(Object.entries(values).filter(([,v]) => v !== ""));
    try { await api(dialog.path,data,dialog.key); setDialog(null); setNotice("Operation completed."); refresh(); }
    catch(e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function login(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true); setError("");
    try { setUser(await api("auth/login",Object.fromEntries(new FormData(e.currentTarget)))); }
    catch(e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const posting = [field("method","Payment method","select",["CASH","BANK","WALLET"]),field("cashier_session_id","Cash session ID (cash only)","number"),field("reference","Reference (non-cash)")];
  function actions(row: Row) {
    const id = row.id, path = screen.endpoint + "/" + id;
    return <div className="actions">
      {["loan-products","lifecycle-policies"].includes(screen.endpoint) && row.status === "DRAFT" && allowed && <button onClick={() => open("Approve product",path+"/approve")}>Approve</button>}
      {screen.endpoint === "approval-requests" && row.status === "PENDING" && allowed && <><button onClick={() => open("Approve request",path+"/approve")}>Approve</button><button onClick={() => open("Reject request",path+"/reject",[field("reason","Reason")])}>Reject</button></>}
      {screen.endpoint === "contracts" && <>
        <button onClick={() => api(path+"/quote").then(setQuote).catch(e=>setError(e.message))}>Quote</button>
        {row.status === "DRAFT" && allowed && <button onClick={() => open("Approve contract",path+"/submit")}>Approve</button>}
        {row.status === "APPROVED" && <button onClick={() => open("Activate and disburse",path+"/activate",posting)}>Activate</button>}
        {row.status === "ACTIVE" && <button onClick={() => open("Record repayment",path+"/payments",[field("amount","Payment amount","number"),...posting])}>Repay</button>}
        {row.status === "ACTIVE" && <><button onClick={() => api(path+"/renewal-quote").then(result=>setNotice("Renewal amount: "+result.amount+" "+result.currency+" • New maturity: "+result.new_maturity)).catch(e=>setError(e.message))}>Renewal quote</button><button onClick={() => open("Renew contract",path+"/renewals",[field("amount","Exact renewal amount","number"),...posting])}>Renew</button><button onClick={() => open("Record delivered notice",path+"/notices",[field("channel","Channel"),field("reference","Delivery evidence")])}>Notice</button>{allowed && <button onClick={() => open("Request forfeiture review",path+"/forfeiture-review",[field("reason","Legal review reference and reason")])}>Review forfeiture</button>}</>}
        {row.status === "FORFEITED" && allowed && <><button onClick={() => open("Request disposal",path+"/disposal-request",[field("reason","Reason"),field("minimum_price","Minimum price","number")])}>Request disposal</button><button onClick={() => open("Record disposal",path+"/disposals",[field("proceeds","Proceeds","number"),field("reference","Payment reference")])}>Dispose</button></>}
        {row.status === "REDEMPTION_PAID" && <button onClick={() => open("Release collateral",path+"/release",[field("recipient_name","Recipient name"),field("ticket_number","Pawn ticket number")])}>Release</button>}
      </>}
      {screen.endpoint === "items" && row.status === "INTAKE_PENDING" && <button onClick={() => open("Confirm custody intake",path+"/intake",[field("location","Storage location")])}>Intake</button>}
      {screen.endpoint === "cashier-sessions" && row.status === "OPEN" && <button onClick={() => open("Close cash session",path+"/close",[field("counted_amount","Counted cash","number")])}>Close</button>}
    </div>;
  }
  if (checking) return <main className="login"><div className="login-card">Loading workspace…</div></main>;
  if (!user) return <main className="login"><div className="login-card"><div className="brand-mark">P</div><p className="eyebrow">PSMS-BMS</p><h1>Welcome back</h1><p>Sign in to your pawn shop workspace.</p><form onSubmit={login}><label>Username<input name="username" autoComplete="username" required /></label><label>Password<input name="password" type="password" autoComplete="current-password" required /></label>{error && <div className="error">{error}</div>}<button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button></form></div></main>;
  const shown = records.filter(row => Object.values(row).some(value => display(value).toLowerCase().includes(search.toLowerCase())));
  return <div className="shell">
    <aside><div className="brand"><div className="brand-mark">P</div><div><strong>PSMS-BMS</strong><small>Pawn management</small></div></div><div className="nav-label">WORKSPACE</div>
      {screens.map((s,i) => <button key={s.endpoint} className={i===active ? "nav selected":"nav"} onClick={()=>{setActive(i);setRecords([]);setSearch("");setError("");setNotice("");}}><span>{s.icon}</span>{s.title}</button>)}
      <div className="sidebar-bottom"><div className="avatar">{user.username[0].toUpperCase()}</div><div><strong>{user.username}</strong><small>{label(user.role.toLowerCase())}</small></div><button title="Sign out" onClick={()=>api("auth/logout",{}).then(()=>setUser(null)).catch(e=>setError(e.message))}>↗</button></div>
    </aside>
    <main className="content"><header><span>Workspace / {screen.title}</span><span className="branch"><i/> Main branch</span></header><section className="heading"><div><p className="eyebrow">PAWN SHOP OPERATIONS</p><h1>{screen.title}</h1><p>{active===0 ? "Monitor your shop activity and outstanding contracts." : "Manage and review your "+screen.title.toLowerCase()+"."}</p></div>{screen.fields && <button className="primary" onClick={()=>open("New "+screen.title.toLowerCase(),screen.endpoint,screen.fields)}>+ New {screen.title.toLowerCase()}</button>}</section>
    {error && !dialog && <div className="error" role="alert">{error}</div>}{notice && <div className="notice" role="status">{notice}</div>}
    {active===0 ? <><div className="metrics">{[["Customers","customers","◎"],["Active contracts","active_contracts","▤"],["Overdue contracts","overdue","◷"],["Items in custody","in_custody","◇"]].map(([title,key,icon])=><article key={key}><div className="metric-top">{title}<span>{icon}</span></div><strong>{display(overview[key])}</strong><small>Current branch</small></article>)}</div><section className="panel"><div className="panel-title"><h2>Recent contracts</h2><button onClick={()=>setActive(3)}>View contracts →</button></div><Table rows={(overview.contracts || []) as Row[]} columns={screens[3].columns}/></section></> :
    <section className="panel"><div className="panel-title"><h2>{screen.title} <span className="count">{records.length}</span></h2><input className="search" placeholder="Search records…" aria-label="Search records" value={search} onChange={e=>setSearch(e.target.value)}/><button onClick={refresh}>Refresh</button></div><Table rows={shown} columns={screen.columns} actions={actions}/></section>}
    </main>
    {dialog && <div className="overlay"><section className="modal" role="dialog" aria-modal="true" aria-label={dialog.title}><div className="panel-title"><h2>{dialog.title}</h2><button onClick={()=>setDialog(null)}>✕</button></div><form onSubmit={submit}>{dialog.fields.map(f=><label key={f.key}>{f.label}{f.options ? <select name={f.key}>{f.options.map(v=><option key={v}>{v}</option>)}</select>:<input name={f.key} type={f.type} step={f.type==="number"?"any":undefined} required={!["description","cashier_session_id","reference"].includes(f.key)}/>}</label>)}{error && <div className="error">{error}</div>}<div className="modal-actions"><button type="button" onClick={()=>setDialog(null)}>Cancel</button><button className="primary" disabled={busy}>{busy?"Saving…":"Confirm"}</button></div></form></section></div>}
    {quote && <div className="overlay"><section className="modal"><div className="panel-title"><h2>Payoff quote</h2><button onClick={()=>setQuote(null)}>✕</button></div>{Object.entries(quote.balances as Row).map(([k,v])=><p className="quote-row" key={k}>{label(k.toLowerCase())}<strong>{display(v)}</strong></p>)}<p className="quote-row total">Total payoff<strong>{display(quote.currency)} {display(quote.payoff)}</strong></p></section></div>}
  </div>;
}
function Table({rows,columns,actions}:{rows:Row[];columns:string[];actions?:(row:Row)=>React.ReactNode}) {
  return <div className="table-scroll"><table><thead><tr>{columns.map(c=><th key={c}>{label(c)}</th>)}{actions&&<th>Actions</th>}</tr></thead><tbody>{rows.length===0?<tr><td colSpan={columns.length+(actions?1:0)} className="empty">No records to display.</td></tr>:rows.map((row,i)=><tr key={String(row.id||i)}>{columns.map(c=><td key={c}>{c==="status"?<span className={"badge "+String(row[c]).toLowerCase()}>{display(row[c]).replaceAll("_"," ")}</span>:display(row[c])}</td>)}{actions&&<td>{actions(row)}</td>}</tr>)}</tbody></table></div>;
}

