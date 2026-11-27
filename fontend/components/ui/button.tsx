import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

type ButtonProps = ComponentProps<"button"> & {
  variant?: "default" | "outline" | "ghost" | "destructive";
  size?: "default" | "sm" | "icon";
};

export function Button({className, variant="outline", size="default", ...props}:ButtonProps) {
  return <button data-slot="button" data-variant={variant} data-size={size}
    className={cn("ui-button",className)} {...props}/>;
}
