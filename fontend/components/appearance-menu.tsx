"use client";
import {useEffect,useRef,useState} from "react";
import {WorkspaceIcon} from "./workspace-icon";

const themes=["Light","Dark","System"] as const;
const accents={Teal:"#106b62",Blue:"#275fa6",Violet:"#7950a6",Rose:"#ac405f",Amber:"#a25414",Green:"#337744"};
const sizes=["Small","Default","Large","Largest"] as const;
type Preferences={theme:typeof themes[number];accent:keyof typeof accents;size:typeof sizes[number]};
const defaults:Preferences={theme:"Light",accent:"Teal",size:"Default"};
const storageKey="psms.appearance.v1";

export function AppearanceMenu(){
  const [prefs,setPrefs]=useState<Preferences>(()=>{
    let saved=defaults;
    try {
      const value=JSON.parse(localStorage.getItem(storageKey)??"null");
      if(value && themes.includes(value.theme) && Object.hasOwn(accents,value.accent) && sizes.includes(value.size))saved=value;
    } catch {}
    return saved;
  });
  const [open,setOpen]=useState(false);
  const box=useRef<HTMLDivElement>(null);
  const trigger=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    const root=document.documentElement;
    const system=matchMedia("(prefers-color-scheme: dark)");
    const apply=()=>{
      root.dataset.mode=prefs.theme==="System"?(system.matches?"dark":"light"):prefs.theme.toLowerCase();
      root.style.setProperty("--user-accent",accents[prefs.accent]);
      root.style.fontSize=({Small:14,Default:16,Large:18,Largest:20}[prefs.size])+"px";
    };
    apply();
    system.addEventListener("change",apply);
    return ()=>system.removeEventListener("change",apply);
  },[prefs]);
  useEffect(()=>{
    if(!open)return;
    function outside(e:Event){if(!box.current?.contains(e.target as Node))setOpen(false);}
    function escape(e:KeyboardEvent){if(e.key==="Escape"){setOpen(false);trigger.current?.focus();}}
    document.addEventListener("pointerdown",outside);
    document.addEventListener("focusin",outside);
    document.addEventListener("keydown",escape);
    return ()=>{document.removeEventListener("pointerdown",outside);document.removeEventListener("focusin",outside);document.removeEventListener("keydown",escape);};
  },[open]);
  const current=prefs;
  function update(value:Preferences){setPrefs(value);try{localStorage.setItem(storageKey,JSON.stringify(value));}catch{}}
  return <div className="appearance" ref={box}>
    <button className="appearance-trigger" title="Appearance" aria-label="Appearance" aria-expanded={open} aria-controls="appearance-panel" ref={trigger} onClick={()=>{document.querySelector("details.account-menu")?.removeAttribute("open");setOpen(!open);}}><WorkspaceIcon name="palette"/><i/></button>
    {open&&<section id="appearance-panel" aria-label="Appearance preferences">
      <header><div><h2>Appearance</h2><p>Preferences for this browser</p></div><button onClick={()=>update(defaults)}><WorkspaceIcon name="reset"/>Reset</button></header>
      <fieldset><legend>Theme</legend><div className="theme-choices">{themes.map(theme=><button key={theme} aria-pressed={current.theme===theme} onClick={()=>update({...current,theme})}><WorkspaceIcon name={theme}/>{theme}</button>)}</div></fieldset>
      <fieldset><legend>Accent colour</legend><div className="swatches">{Object.entries(accents).map(([accent,color])=><button key={accent} title={accent} aria-label={accent} aria-pressed={current.accent===accent} style={{background:color}} onClick={()=>update({...current,accent:accent as keyof typeof accents})}>{current.accent===accent&&<WorkspaceIcon name="check"/>}</button>)}</div></fieldset>
      <fieldset><legend>Text size</legend><div className="size-choices">{sizes.map((size,i)=><button key={size} title={size} aria-label={size+" text"} aria-pressed={current.size===size} style={{fontSize:14+3*i}} onClick={()=>update({...current,size})}>A</button>)}</div><p className="size-caption">{current.size}</p></fieldset>
    </section>}
  </div>;
}
