import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";
export function Input({className,...props}:ComponentProps<"input">) {
  return <input data-slot="input" className={cn("ui-input",className)} {...props}/>;
}
export function Textarea({className,...props}:ComponentProps<"textarea">) {
  return <textarea data-slot="textarea" className={cn("ui-input",className)} {...props}/>;
}
export function NativeSelect({className,...props}:ComponentProps<"select">) {
  return <select data-slot="native-select" className={cn("ui-input",className)} {...props}/>;
}
