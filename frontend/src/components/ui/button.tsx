import type { ButtonHTMLAttributes } from "react";
import { cva } from "class-variance-authority";
import { cn } from "../../lib/utils";
const styles = cva(
  "button inline-flex items-center justify-center gap-2 transition-colors disabled:opacity-60",
);
export function Button({
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={cn(styles(), className)} {...props} />;
}
