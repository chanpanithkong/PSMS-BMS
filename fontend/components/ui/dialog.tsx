"use client";
import {useEffect,useRef,type ReactNode} from "react";
import {Button} from "./button";

export function Dialog({title,onClose,children}:{title:string;onClose:()=>void;children:ReactNode}) {
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const dialog=ref.current;
    dialog?.showModal();
    return ()=>dialog?.close();
  },[]);
  return <dialog ref={ref} data-slot="dialog-content" className="work-dialog" aria-label={title}
    onCancel={event=>{event.preventDefault();onClose();}}>
    <div data-slot="dialog-header" className="panel-title">
      <h2 data-slot="dialog-title">{title}</h2>
      <Button type="button" variant="ghost" aria-label="Close dialog" onClick={onClose}>Close</Button>
    </div>
    {children}
  </dialog>;
}
