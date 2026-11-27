"use client";
import {Button} from "@/components/ui/button";
import {Input,NativeSelect} from "@/components/ui/input";
import {Table as UiTable,TableHeader,TableBody,TableRow,TableHead,TableCell} from "@/components/ui/table";
import {useState,useEffect,type FormEvent} from "react";
import {api,type Row} from "./client";
import {RecordSelect} from "./workspace";

type Spec={code:string;name:string};
type Result={report:string;as_of:string;rows:Row[]};
export function ReportCenter(){
  const [catalog,setCatalog]=useState<Spec[]>([]),[code,setCode]=useState(""),[error,setError]=useState("");
  const [result,setResult]=useState<Result|null>(null),[exportPath,setExportPath]=useState(""),[busy,setBusy]=useState(false),[search,setSearch]=useState("");
  const today=new Date().toLocaleDateString("en-CA",{timeZone:"Asia/Phnom_Penh"});
  useEffect(()=>{api("report-catalog").then(data=>{setCatalog(data);setCode(data[0]?.code||"");}).catch(e=>setError(e.message));},[]);
  async function run(e:FormEvent<HTMLFormElement>){
    e.preventDefault();setError("");setBusy(true);setResult(null);const query=new URLSearchParams();
    new FormData(e.currentTarget).forEach((v,k)=>{if(v)query.set(k,String(v));});
    try{const r=await api("report-catalog/"+code+"?"+query);setResult(r);setSearch("");setExportPath("/api/report-catalog/"+code+"/excel?"+query);}
    catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  const columns=Array.from(new Set(result?.rows.flatMap(Object.keys)));
  const visible=result?.rows.filter(row=>Object.values(row).some(v=>String(v??"").toLowerCase().includes(search.toLowerCase())))||[];
  const current=["01","02","07","08","09"].includes(code);
  return <section className="panel report-center"><form onSubmit={run}><fieldset disabled={busy}><label>Report<NativeSelect value={code} onChange={e=>{setCode(e.target.value);setResult(null);setError("");}}>{catalog.map(c=><option key={c.code} value={c.code}>RPT-{c.code} · {c.name}</option>)}</NativeSelect></label>
    {!current&&<><label>From<Input name="start" type="date" defaultValue={today} required/></label><label>Through<Input name="end" type="date" defaultValue={today} required/></label></>}
    {code==="07"&&<label>Maturity window (days)<Input type="number" name="window" defaultValue={7} min={1} max={365} required/></label>}
    {code==="03"&&<RecordSelect path="customers" name="customer_id" label="Customer" searchable/>}
    <Button className="primary" disabled={!code}>{busy?"Running…":"Run report"}</Button></fieldset></form>
    {error&&<p className="error" role="alert">{error}</p>}{result&&<section className="report-output"><div className="panel-title"><h2>{result.report}</h2><span>{result.as_of}</span><a href={exportPath} download>Excel</a><Button onClick={()=>window.print()}>Print / PDF</Button></div><Input className="search" aria-label="Filter report results" placeholder="Filter results" value={search} onChange={e=>setSearch(e.target.value)}/>
    <div className="table-scroll"><UiTable><TableHeader><TableRow>{columns.map(k=><TableHead key={k}>{k.replaceAll("_"," ")}</TableHead>)}</TableRow></TableHeader><TableBody>{visible.map((row,i)=><TableRow key={i}>{columns.map(k=><TableCell key={k}>{String(row[k]??"—")}</TableCell>)}</TableRow>)}</TableBody></UiTable></div><p className="report-count">{visible.length} records</p></section>}</section>;
}
