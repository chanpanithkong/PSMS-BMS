"use client";
import {Button} from "@/components/ui/button";
import {Input,NativeSelect} from "@/components/ui/input";
import {Table as UiTable,TableHeader,TableBody,TableRow,TableHead,TableCell} from "@/components/ui/table";
import {Dialog} from "@/components/ui/dialog";
import {useEffect,useState,type ReactNode} from "react";
import {api,type Row} from "./client";

export function DialogFrame({title,close,children}:{title:string;close:()=>void;children:ReactNode}){
  return <Dialog title={title} onClose={close}>{children}</Dialog>;
}

function useData<T,>(path:string){
  const [state,setState]=useState<{path:string;data?:T;error?:string}>({path:""});
  useEffect(()=>{let alive=true;api(path).then(data=>{if(alive)setState({path,data});}).catch(e=>{if(alive)setState({path,error:e.message});});return ()=>{alive=false;};},[path]);
  return state.path===path?state:{path};
}

export function RecordSelect({name,label,path,filter,describe,onPick,searchable=false,value,required=true}:{name:string;label:string;path:string;filter?:(r:Row)=>boolean;describe?:(r:Row)=>string;onPick?:(r:Row|undefined)=>void;searchable?:boolean;value?:Row;required?:boolean}){
  const [search,setSearch]=useState("");
  const url=searchable?path+(path.includes("?")?"&":"?")+"q="+encodeURIComponent(search):path;
  const {data,error}=useData<Row[]>(url);
  const rows=(data||[]).filter(r=>!filter||filter(r));
  if(value&&!rows.some(r=>r.id===value.id))rows.unshift(value);
  return <div className="lookup">{searchable&&<label>Find customer<Input type="search" value={search} placeholder="Search by name or phone" onChange={e=>setSearch(e.target.value)}/></label>}
    <label>{label}<NativeSelect name={name} required={required} value={onPick?String(value?.id??""):undefined} defaultValue={onPick?undefined:""} onChange={e=>onPick?.(rows.find(r=>String(r.id)===e.target.value))}>
      <option value="">{data?"Select "+label.toLowerCase():"Loading records…"}</option>{rows.map(r=><option key={String(r.id)} value={String(r.id)}>{describe?describe(r):String(r.name)+" (#"+r.id+")"}</option>)}</NativeSelect></label>
    {error?<p role="alert">{error}</p>:data&&rows.length===0?<p>No matching records.</p>:null}</div>;
}

const steps=["Customer","Collateral","Loan terms","Review"];
export function ContractWizard({close,saved}:{close:()=>void;saved:(id:number)=>void}){
  const [step,setStep]=useState(0),[customer,setCustomer]=useState<Row>(),[item,setItem]=useState<Row>(),[product,setProduct]=useState<Row>();
  const [principal,setPrincipal]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState("");
  const details:Record<string,unknown>={"Customer":customer?.name,"Pledged item":item?.name,"Loan product":product?.name,"Principal":product?.currency+" "+principal,"Annual rate":product?Number(product.annual_rate)*100+"%":"","Term":product?.term_days+" days","Fixed fee":product?.fee};
  return <DialogFrame title="New pawn contract" close={()=>{if(!busy)close();}}><ol className="steps">{steps.map((s,i)=><li key={s} aria-current={step===i?"step":undefined}>{i+1}. {s}</li>)}</ol>
    <form onSubmit={async e=>{e.preventDefault();setError("");if(step<3){setStep(step+1);return;}setBusy(true);try{const r=await api("contracts",{customer_id:customer?.id,item_id:item?.id,product_id:product?.id,principal});saved(r.id);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}}>
    {step===0&&<RecordSelect name="customer" label="Customer" path="customers" searchable value={customer} filter={r=>r.status==="ACTIVE"} onPick={r=>{setCustomer(r);setItem(undefined);}} describe={r=>r.name+" · "+r.phone}/>}
    {step===1&&<RecordSelect name="item" label="Eligible collateral" path={"customers/"+customer?.id+"/eligible-items"} value={item} onPick={setItem} describe={r=>r.name+" · "+r.category+" · appraised "+r.assessed_value}/>}
    {step===2&&<><RecordSelect name="product" label="Approved loan product" path="loan-products" value={product} filter={r=>r.status==="ACTIVE"} onPick={setProduct} describe={r=>r.name+" · "+r.currency+" · "+r.term_days+" days"}/><label>Principal {product?.currency}<Input type="number" step=".01" min=".01" required value={principal} onChange={e=>setPrincipal(e.target.value)}/></label>{product&&<p>Maximum loan-to-value {Number(product.max_ltv)*100}%. Appraised value {item?.assessed_value}.</p>}</>}
    {step===3&&<><Facts data={details}/><p>Saving creates a draft for approval.</p></>}
    {error&&<p className="error" role="alert">{error}</p>}<div className="modal-actions">{step>0&&<Button type="button" disabled={busy} onClick={()=>setStep(step-1)}>Back</Button>}<Button className="primary" disabled={busy}>{step===3?"Save draft":"Continue"}</Button></div></form></DialogFrame>;
}

function caption(k:string){return k.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());}
function Facts({data}:{data:Record<string,unknown>}){
  return <dl className="facts">{Object.entries(data).map(([k,v])=><div key={k}><dt>{caption(k)}</dt><dd>{String(v??"—")}</dd></div>)}</dl>;
}
function List({title,rows,columns}:{title:string;rows:Row[];columns:string[]}){
  return <section className="detail-section"><h3>{title}</h3>{rows.length?<div className="table-scroll"><UiTable><TableHeader><TableRow>{columns.map(c=><TableHead key={c}>{caption(c)}</TableHead>)}</TableRow></TableHeader><TableBody>{rows.map((r,i)=><TableRow key={i}>{columns.map(c=><TableCell key={c}>{c==="reversed"?(r[c]?"Reversed":"Posted"):String(r[c]??"—")}</TableCell>)}</TableRow>)}</TableBody></UiTable></div>:<p>No records.</p>}</section>;
}
type Detail={payment:Row;renewals:Row[];notices:Row[];documents:Row[];identifications:Row[];customer:Row|string;contract:Row;session:Row;expected:string;difference:string;balances:Row;product:string;item:string;items:Row[];contracts:Row[];payments:Row[];allocations:Row[];charges:Row[];movements:Row[]};
export function DetailPanel({path,title,close}:{path:string;title:string;close:()=>void}){
  const {data,error}=useData<Detail>(path);
  return <DialogFrame title={title} close={close}>{error?<div className="error">{error}</div>:!data?<p>Loading record…</p>:path.endsWith("/profile")?<><Facts data={data.customer as Row}/><List title="Verified identification" rows={data.identifications||[]} columns={["id_type","last_four","issuer","expiry","verified_on"]}/><List title="Contracts" rows={data.contracts} columns={["id","principal","currency","status","maturity_date"]}/><List title="Pledged items" rows={data.items} columns={["name","category","assessed_value","status"]}/><List title="Payments" rows={data.payments} columns={["business_date","amount","currency","method","reversed"]}/></>:path.startsWith("payments/")?<><Facts data={data.payment}/><List title="Payment allocations" rows={data.allocations} columns={["component","amount"]}/><section className="detail-section"><h3>Receipts</h3>{(data.documents||[]).map(r=><p key={String(r.id)}><a href={"/api/documents/"+r.id+"/pdf"} target="_blank" rel="noopener noreferrer">{r.number}</a></p>)}</section></>:path.endsWith("/reconciliation")?<><Facts data={{currency:data.session.currency,status:data.session.status,opening_float:data.session.opening_amount,expected_cash:data.expected,counted_cash:data.session.counted_amount,difference:data.difference}}/><List title="Cash movements" rows={data.movements} columns={["id","kind","amount","contract_id"]}/></>:<><Facts data={{customer:data.customer,item:data.item,product:data.product,status:data.contract.status,principal:data.contract.principal,currency:data.contract.currency,maturity:data.contract.maturity_date}}/><h3>Balances</h3><Facts data={data.balances}/><List title="Loan charges" rows={data.charges} columns={["business_date","component","amount"]}/><List title="Payment allocations" rows={data.allocations} columns={["payment_id","component","amount","reversed"]}/><List title="Renewals" rows={data.renewals||[]} columns={["previous_maturity","new_maturity","created_at"]}/><List title="Delivered notices" rows={data.notices||[]} columns={["delivered_on","channel","reference"]}/><section className="detail-section"><h3>Issued documents</h3>{(data.documents||[]).map(r=><p key={String(r.id)}><a href={"/api/documents/"+r.id+"/pdf"} target="_blank" rel="noopener noreferrer">{r.number} ({r.kind})</a></p>)}</section></>}</DialogFrame>;
}
