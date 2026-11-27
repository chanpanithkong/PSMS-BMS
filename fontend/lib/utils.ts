/** Combine optional local component classes without runtime dependencies. */
export function cn(...classes: Array<string | undefined | null | false>) {
  return classes.filter(Boolean).join(" ");
}
