import { useState } from "react";
import { CalendarClock, GripVertical, MoveRight, TriangleAlert } from "lucide-react";
import { amount, type User } from "../data";
import { Menu } from "../shell/Menu";
import { Link } from "../shell/router";
import {
  dubaiDate,
  dubaiToday,
  initials,
  recordLink,
  request,
  stages,
  text,
  type Row,
  type Summary,
} from "./model";

const terminal = ["Won", "Lost"];

/**
 * Sales pipeline board. Moves are optimistic: the card moves immediately and is
 * restored if the server rejects the change (for example a stale version).
 * Won goes through conversion and Lost requires a reason, so both open dialogs.
 */
export function Board({
  items,
  s,
  user,
  onChanged,
  onDialog,
  onMessage,
}: {
  items: Row[];
  s: Summary;
  user: User;
  onChanged: () => void;
  onDialog: (action: "Convert lead" | "Move stage", row: Row, stage?: string) => void;
  onMessage: (text: string, error?: boolean) => void;
}) {
  const [local, setLocal] = useState<Record<number, string>>({});
  const [over, setOver] = useState("");
  const [pending, setPending] = useState<number>();
  // Versions returned by the server since the board was loaded, so a second move need not wait for a reload.
  const [versions, setVersions] = useState<Record<number, number>>({});
  const stageOf = (r: Row) => local[r.id] || text(r, "stage");
  const founder = (id: unknown) =>
    s.founders.find((f) => f.id === id)?.name || "Unassigned";
  const today = dubaiToday();

  async function move(r: Row, to: string) {
    const from = stageOf(r);
    if (from === to) return;
    if (terminal.includes(from)) {
      onMessage(text(r, "name") + " is " + from + " and can no longer change stage.", true);
      return;
    }
    if (to === "Won") return onDialog("Convert lead", r);
    if (to === "Lost") return onDialog("Move stage", r, "Lost");
    setLocal((m) => ({ ...m, [r.id]: to }));
    setPending(r.id);
    try {
      const saved = await request<{ version: number }>("leads/" + r.id, user, "PATCH", {
        version: Math.max(Number(r.version), versions[r.id] ?? 0),
        stage: to,
      });
      setVersions((v) => ({ ...v, [r.id]: saved.version }));
      onMessage(text(r, "name") + " moved to " + to + ".");
      onChanged();
    } catch (e) {
      setLocal((m) => {
        const next = { ...m };
        delete next[r.id];
        return next;
      });
      onMessage(
        (e as Error).message + " The board has been refreshed.",
        true,
      );
      onChanged();
    } finally {
      setPending(undefined);
    }
  }

  return (
    <div className="board" role="region" aria-label="Sales pipeline board" tabIndex={0}>
      {stages.map((stage, i) => {
        const cards = items.filter((r) => stageOf(r) === stage);
        const shownValue = cards.reduce((a, r) => a + Number(r.value || 0), 0);
        return (
          <section
            key={stage}
            className={"column" + (over === stage ? " over" : "")}
            aria-label={stage + " stage"}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(stage);
            }}
            onDragLeave={() => setOver("")}
            onDrop={(e) => {
              e.preventDefault();
              setOver("");
              const r = items.find(
                (x) => x.id === Number(e.dataTransfer.getData("text/plain")),
              );
              if (r) void move(r, stage);
            }}
          >
            <header className={"column-head c" + i}>
              <h3>{stage}</h3>
              <span className="count">{cards.length}</span>
              <small>
                AED {amount(shownValue)}
                {cards.length !== s.pipeline[i].count &&
                  " shown · " + s.pipeline[i].count + " total"}
              </small>
            </header>
            <div className="column-body">
              {cards.map((r) => {
                const due = text(r, "next_followup");
                const late = due && due < today;
                const fixed = terminal.includes(stageOf(r)) || !!r.archived;
                return (
                  <article
                    key={r.id}
                    className={"deal" + (pending === r.id ? " pending" : "")}
                    draggable={!fixed}
                    onDragStart={(e) => {
                      e.dataTransfer.setData("text/plain", String(r.id));
                      e.dataTransfer.effectAllowed = "move";
                    }}
                    aria-busy={pending === r.id}
                  >
                    <div className="deal-top">
                      {!fixed && <GripVertical size={14} aria-hidden className="grip" />}
                      <small>{text(r, "ref")}</small>
                      <span className={"prio " + text(r, "priority").toLowerCase()}>
                        {text(r, "priority")}
                      </span>
                    </div>
                    <Link href={recordLink("lead", r.id)} className="deal-name">
                      {text(r, "name")}
                    </Link>
                    <span className="deal-value">
                      {r.value === null || r.value === undefined
                        ? "No estimate"
                        : "AED " + amount(text(r, "value"))}
                    </span>
                    <div className="deal-foot">
                      <span className="mini-avatar" title={founder(r.owner_id)} aria-hidden>
                        {initials(founder(r.owner_id))}
                      </span>
                      <span className="sr-only">Owner {founder(r.owner_id)}</span>
                      {due ? (
                        <small className={late ? "late-text" : ""}>
                          {late ? <TriangleAlert size={12} aria-hidden /> : <CalendarClock size={12} aria-hidden />}
                          {late ? "Overdue · " : ""}
                          {dubaiDate(due).replace(/ \d{4}$/, "")}
                        </small>
                      ) : (
                        <small>No follow-up</small>
                      )}
                      {!fixed && (
                        <Menu
                          label={"Move " + text(r, "name") + " to stage"}
                          className="move-menu"
                          trigger={<MoveRight size={15} />}
                        >
                          {(close) =>
                            stages
                              .filter((x) => x !== stageOf(r))
                              .map((x) => (
                                <button
                                  key={x}
                                  role="menuitem"
                                  onClick={() => {
                                    close();
                                    void move(r, x);
                                  }}
                                >
                                  Move to {x}
                                  {x === "Won" ? " (convert)" : x === "Lost" ? " (reason)" : ""}
                                </button>
                              ))
                          }
                        </Menu>
                      )}
                    </div>
                    {stageOf(r) === "Lost" && text(r, "lost_reason") && (
                      <small className="lost-reason">Lost: {text(r, "lost_reason")}</small>
                    )}
                  </article>
                );
              })}
              {!cards.length && <p className="column-empty">No leads</p>}
            </div>
          </section>
        );
      })}
    </div>
  );
}
