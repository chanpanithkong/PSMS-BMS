"use client";
import {useEffect,useState} from "react";
import {Card} from "@/components/ui/card";
import {api} from "./client";

type Day = {date:string; disbursed:string; net_payments:string};
type Activity = {currency:string; outstanding:string; series:Day[]};
type Summary = {currency:string; outstanding_principal:string; disbursed:string; payments:string};

function Trend({days,currency}:{days:Day[];currency:string}) {
  const values = days.flatMap(day=>[Number(day.disbursed),Number(day.net_payments)]);
  const low=Math.min(0,...values), high=Math.max(1,...values);
  const x=(index:number)=>58+index*464/Math.max(days.length-1,1);
  const y=(value:number)=>146-(value-low)*126/(high-low);
  return <svg className="trend-plot" viewBox="0 0 548 174" role="img" aria-label={currency+" disbursements and net payments by date"}>
    {[0,1,2,3].map(tick=>{const amount=low+(high-low)*tick/3;return <g key={tick}><line x1="52" x2="526" y1={y(amount)} y2={y(amount)} stroke="#e1e9e8"/><text x="45" y={y(amount)+4} textAnchor="end">{Intl.NumberFormat("en",{notation:"compact",maximumFractionDigits:1}).format(amount)}</text></g>;})}
    {(["disbursed","net_payments"] as const).map((key,i)=><g key={key} stroke={i?"#a05f25":"#15756e"} fill={i?"#a05f25":"#15756e"}><polyline points={days.map((d,j)=>x(j)+","+y(Number(d[key]))).join(" ")} fill="none" strokeWidth="2.4"/>{days.map((d,j)=><circle key={d.date} cx={x(j)} cy={y(Number(d[key]))} r="3"><title>{d.date} · {currency} {d[key]}</title></circle>)}</g>)}
    {days.map((d,j)=><text key={d.date} x={x(j)} y="167" textAnchor="middle">{d.date.slice(5)}</text>)}
  </svg>;
}

export function FinancialCharts(){
  const [daily,setDaily]=useState<Activity[]>([]);
  const [summary,setSummary]=useState<Summary[]>([]);
  const [ready,setReady]=useState(false);
  const [error,setError]=useState("");
  const [selection,setSelection]=useState("");
  useEffect(()=>{
    let live=true;
    Promise.allSettled([api("dashboard/financial"),api("reports/financial")]).then(([activity,totals])=>{
      if(!live)return;
      if(activity.status==="fulfilled")setDaily(activity.value);
      if(totals.status==="fulfilled")setSummary(totals.value);
      if(activity.status==="rejected" && totals.status==="rejected")setError("Financial activity could not be loaded.");
      setReady(true);
    });
    return ()=>{live=false;};
  },[]);
  const currencies=Array.from(new Set([...daily,...summary].map(row=>row.currency)));
  const currency=currencies.includes(selection)?selection:currencies[0];
  const activity=daily.find(d=>d.currency===currency), totals=summary.find(d=>d.currency===currency);
  const money=(v:string|number)=>Intl.NumberFormat("en",{style:"currency",currency}).format(Number(v));
  return <section className="analysis-strip" aria-label="Financial activity">
    <Card className="panel finance-panel"><header><h2>{activity?"Seven-day cash flow":"Lending activity"}</h2>{currency&&<select aria-label="Financial currency" value={currency} onChange={e=>setSelection(e.target.value)}>{currencies.map(c=><option key={c}>{c}</option>)}</select>}</header>
      {error?<p role="alert">{error}</p>:!ready?<p>Loading activity…</p>:activity?.series.length?<><div className="trend-key"><span>Disbursed</span><span>Net payments</span></div><Trend days={activity.series} currency={currency}/></>:totals?<div className="amount-bars">{[["Disbursed",totals.disbursed],["Net payments",totals.payments]].map(([name,v])=><div key={name}><div>{name}<strong>{money(v)}</strong></div><meter aria-label={name+" magnitude"} min="0" max={Math.max(1,Math.abs(Number(totals.disbursed)),Math.abs(Number(totals.payments)))} value={Math.abs(Number(v))}/></div>)}</div>:<p>No activity recorded.</p>}
    </Card>
    <Card className="panel finance-panel"><header><h2>Portfolio summary</h2></header>{currency?<dl className="summary-lines"><div><dt>Outstanding principal</dt><dd>{money(activity?.outstanding??totals?.outstanding_principal??0)}</dd></div>{totals&&<><div><dt>Total disbursed</dt><dd>{money(totals.disbursed)}</dd></div><div><dt>Net payments</dt><dd>{money(totals.payments)}</dd></div></>}</dl>:<p>{ready?"No figures available.":"Loading summary…"}</p>}</Card>
  </section>;
}
