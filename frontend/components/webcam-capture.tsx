"use client";
/** Webcam photo capture (FR-CUS-010 AC1: uses the browser camera permission). Produces a JPEG; nothing leaves the
 *  browser until the user chooses "Use photo". The camera is released when the dialog closes. */
import { t as tr } from "@/lib/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, RotateCcw, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Alert, Dialog, DialogContent } from "@/components/ui/primitives";

export function WebcamCapture({ open, onOpenChange, onCapture, title = "Take photo" }: {
  open: boolean; onOpenChange: (o: boolean) => void; onCapture: (file: File) => Promise<void>; title?: string;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [shot, setShot] = useState<{ blob: Blob; url: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const stop = useCallback(() => { stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; }, []);
  const start = useCallback(async () => {
    setProblem(null);
    if (!navigator.mediaDevices?.getUserMedia) { setProblem("This browser cannot use a camera here. Camera access needs HTTPS (or localhost). Upload a photo instead."); return; }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 960 }, facingMode: "user" }, audio: false });
      if (video.current) { video.current.srcObject = stream.current; await video.current.play(); }
    } catch (e) {
      const name = (e as DOMException)?.name;
      setProblem(name === "NotAllowedError" ? "Camera permission was refused. Allow the camera for this site in the browser, or upload a photo instead."
        : name === "NotFoundError" ? "No camera was found. Upload a photo instead." : "The camera could not be started. Upload a photo instead.");
    }
  }, []);

  useEffect(() => {
    if (!open) { stop(); return; }
    let cancelled = false;
    queueMicrotask(() => { if (!cancelled) void start(); });
    return () => { cancelled = true; stop(); };
  }, [open, start, stop]);
  useEffect(() => () => { if (shot) URL.revokeObjectURL(shot.url); }, [shot]);

  const capture = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d")!.drawImage(v, 0, 0);
    c.toBlob((b) => { if (b) { setShot({ blob: b, url: URL.createObjectURL(b) }); stop(); } }, "image/jpeg", 0.9);
  };
  const retake = () => { setShot(null); void start(); };
  const use = async (blob: Blob, name: string) => {
    setBusy(true);
    try { await onCapture(new File([blob], name, { type: blob.type || "image/jpeg" })); setShot(null); onOpenChange(false); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => { if (!busy) { if (!o) setShot(null); onOpenChange(o); } }}>
      <DialogContent title={title} description={tr("The browser asks for camera permission. Make sure the customer agrees to the photograph.")}>
        {problem && <Alert tone="warning">{problem}</Alert>}
        <div className="overflow-hidden rounded-md border bg-black">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {shot ? <img src={shot.url} alt={tr("Captured photo")} className="aspect-[4/3] w-full object-contain" />
            : <video ref={video} playsInline muted className="aspect-[4/3] w-full object-contain" aria-label={tr("Camera preview")} />}
        </div>
        <div className="flex flex-wrap justify-between gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-sm text-primary hover:underline"><Upload className="size-4" /> {tr("Upload a photo instead")}
            <input type="file" accept="image/jpeg,image/png" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) void use(f, f.name); }} /></label>
          {shot ? <div className="flex gap-2"><Button variant="outline" disabled={busy} onClick={retake}><RotateCcw /> {tr("Retake")}</Button>
            <Button disabled={busy} onClick={() => use(shot.blob, "customer-photo.jpg")}>{tr("Use photo")}</Button></div>
            : <Button disabled={!!problem || busy} onClick={capture}><Camera /> {tr("Capture")}</Button>}
        </div>
      </DialogContent>
    </Dialog>
  );
}
