"use client";
import {Button} from "@/components/ui/button";
import {Input,NativeSelect} from "@/components/ui/input";
import {useEffect,useState} from "react";
import {api,type Row} from "./client";
import {DialogFrame} from "./workspace";

export function InventoryPanel({id,role,close,changed}:{id:number;role:string;close:()=>void;changed:()=>void}){
  const [data,setData]=useState<{count:Row;lines:Row[]}|null>(null);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const path="inventory-counts/"+id;
  useEffect(()=>{let live=true;api(path).then(r=>{if(live)setData(r);}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[path]);
  async function post(suffix:string,body:Record<string,unknown>){
    setBusy(true);setError("");
    try{await api(path+suffix,body);setData(await api(path));changed();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  return <DialogFrame title={"Inventory count #"+id} close={close}>
    {error&&<p className="error" role="alert">{error}</p>}
    {data&&<><p>{data.count.location} · {data.count.status}</p><p>{data.lines.filter(l=>l.observation).length} of {data.lines.length} items observed</p>
      {data.lines.map(l=><form className="count-line" key={String(l.item_id)} onSubmit={e=>{e.preventDefault();void post("/items/"+l.item_id,Object.fromEntries(new FormData(e.currentTarget)));}}>
        <strong>{l.item_name} (#{l.item_id})</strong>
        <fieldset disabled={busy||data.count.status!=="OPEN"||!["OWNER","CUSTODIAN"].includes(role)}>
          <label>Observation<NativeSelect name="observation" required defaultValue={String(l.observation||"")}><option value="">Select observation</option><option>PRESENT</option><option>MISSING</option><option>DAMAGED</option></NativeSelect></label>
          <label>Discrepancy note<Input name="note" defaultValue={String(l.note||"")} /></label>
          <Button>Save observation</Button>
        </fieldset>
      </form>)}
      {data.count.status==="OPEN"&&["OWNER","MANAGER"].includes(role)&&<Button className="primary" disabled={busy||data.lines.some(l=>!l.observation)} onClick={()=>post("/close",{})}>Review and close count</Button>}</>}
  </DialogFrame>;
}
