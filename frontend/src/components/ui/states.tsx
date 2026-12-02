import type { ReactNode } from "react";
import { Inbox, TriangleAlert } from "lucide-react";

export function Card({
  title,
  sub,
  badge,
  action,
  children,
  className = "",
}: {
  title: string;
  sub?: string;
  badge?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={"card " + className} aria-label={title}>
      <div className="card-head">
        <div>
          <h2>
            {title} {badge}
          </h2>
          {sub && <p className="card-sub">{sub}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Badge({
  kind,
  children,
}: {
  kind: "live" | "demo" | "planned" | "warn";
  children: ReactNode;
}) {
  return <span className={"badge " + kind}>{children}</span>;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={"skeleton " + className} aria-hidden />;
}

export function Empty({
  title,
  text,
  action,
}: {
  title: string;
  text?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <Inbox size={22} aria-hidden />
      <b>{title}</b>
      {text && <p>{text}</p>}
      {action}
    </div>
  );
}

export function ErrorState({
  message,
  retry,
}: {
  message: string;
  retry?: () => void;
}) {
  return (
    <div className="error-state" role="alert">
      <TriangleAlert size={18} aria-hidden />
      <span>{message}</span>
      {retry && (
        <button className="btn ghost" onClick={retry}>
          Retry
        </button>
      )}
    </div>
  );
}
