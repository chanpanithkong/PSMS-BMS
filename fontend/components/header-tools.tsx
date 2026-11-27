"use client";
import {useEffect,useRef,useState} from "react";
import {api} from "@/app/client";
import {WorkspaceIcon} from "./workspace-icon";

type Task={screen:string;record:number;task:string};
export function HeaderTools({onNavigate}:{onNavigate:(screen:string,record?:number)=>void}){
  const [tasks,setTasks]=useState<Task[]|null>(null);
  const [error,setError]=useState(false);
  const [full,setFull]=useState(false);
  const [fullError,setFullError]=useState("");
  const panel=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    let live=true;
    let sequence=0;
    const box=panel.current;
    async function load(){
      const request=++sequence;
      try {
        const result:Task[]=await api("work-queue");
        if(live && request===sequence){setTasks(result);setError(false);}
      } catch {if(live && request===sequence){setTasks(null);setError(true);}}
    }
    function onToggle(){if(box?.matches(":popover-open"))void load();}
    function fullscreenChanged(){setFull(Boolean(document.fullscreenElement));}
    void load();
    fullscreenChanged();
    box?.addEventListener("toggle",onToggle);
    window.addEventListener("focus",load);
    document.addEventListener("fullscreenchange",fullscreenChanged);
    return ()=>{live=false;box?.removeEventListener("toggle",onToggle);window.removeEventListener("focus",load);document.removeEventListener("fullscreenchange",fullscreenChanged);};
  },[]);
  function go(screen:string,record?:number){panel.current?.hidePopover();onNavigate(screen,record);}
  return <div className="header-tools">
    <button className="fullscreen-tool" title={full?"Exit full screen":"Full screen"} aria-label={full?"Exit full screen":"Full screen"} aria-pressed={full} onClick={async()=>{
      try {if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();setFullError("");}
      catch {setFullError("Full screen is unavailable in this browser window.");}
    }}><WorkspaceIcon name={full?"shrink":"expand"}/></button>
    {fullError&&<button className="fullscreen-error" aria-label={fullError+" Dismiss"} onClick={()=>setFullError("")}>{fullError} ×</button>}
    <button popoverTarget="pending-work" className="queue-trigger" title="Pending work" aria-label={"Pending work"+(tasks?", "+tasks.length+" tasks":"")} onClick={()=>document.querySelector("details.account-menu")?.removeAttribute("open")}><WorkspaceIcon name="bell"/>{!!tasks?.length&&<span>{tasks.length>99?"99+":tasks.length}</span>}</button>
    <div popover="auto" id="pending-work" ref={panel} aria-label="Pending work">
      <header><h2>Pending work</h2><small>{tasks?.length??"—"}</small></header>
      {error?<p role="status">Couldn’t load the work queue.</p>:tasks===null?<p>Loading work queue…</p>:tasks.length===0?<p>You have no pending tasks.</p>:<ul>{tasks.slice(0,5).map(t=><li key={t.screen+t.record+t.task}><button onClick={()=>go(t.screen,t.record)}><strong>{t.task}</strong><span>Record #{t.record}</span></button></li>)}</ul>}
      <button className="queue-footer" onClick={()=>go("work-queue")}>View work queue →</button>
    </div>
  </div>;
}
