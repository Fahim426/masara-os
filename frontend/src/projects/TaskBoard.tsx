import { useState } from "react";
import { CalendarClock, GripVertical, ListChecks, MessageSquare, MoveRight, TriangleAlert } from "lucide-react";
import type { User } from "../data";
import { Menu } from "../shell/Menu";
import { dubaiDate, dubaiToday, initials } from "../crm/model";
import { call, taskStatuses, type Task } from "./api";

/**
 * Task board for one project. Moves are optimistic and roll back if the server
 * refuses them; each card tracks the version the server returned so quick
 * successive moves do not need a reload. Every move is also available from the
 * per-card Move menu for keyboard and touch users.
 */
export function TaskBoard({
  items,
  user,
  onOpen,
  onChanged,
  onMessage,
  readOnly,
}: {
  items: Task[];
  user: User;
  onOpen: (t: Task) => void;
  onChanged: () => void;
  onMessage: (text: string, error?: boolean) => void;
  readOnly?: boolean;
}) {
  const [local, setLocal] = useState<Record<number, string>>({});
  const [versions, setVersions] = useState<Record<number, number>>({});
  const [over, setOver] = useState("");
  const [pending, setPending] = useState<number>();
  const statusOf = (t: Task) => local[t.id] || t.status;
  const today = dubaiToday();

  async function move(t: Task, to: string) {
    if (statusOf(t) === to || readOnly) return;
    setLocal((m) => ({ ...m, [t.id]: to }));
    setPending(t.id);
    try {
      const saved = await call<{ version: number }>("/tasks/" + t.id, user, "PATCH", {
        version: Math.max(t.version, versions[t.id] ?? 0),
        status: to,
      });
      setVersions((v) => ({ ...v, [t.id]: saved.version }));
      onMessage(t.title + " moved to " + to + ".");
      onChanged();
    } catch (e) {
      setLocal((m) => {
        const next = { ...m };
        delete next[t.id];
        return next;
      });
      onMessage((e as Error).message + " The board has been refreshed.", true);
      onChanged();
    } finally {
      setPending(undefined);
    }
  }

  return (
    <div className="board task-board" role="region" aria-label="Task board" tabIndex={0}>
      {taskStatuses.map((status, i) => {
        const cards = items.filter((t) => statusOf(t) === status);
        return (
          <section
            key={status}
            className={"column" + (over === status ? " over" : "")}
            aria-label={status + " column"}
            onDragOver={(e) => {
              if (readOnly) return;
              e.preventDefault();
              setOver(status);
            }}
            onDragLeave={() => setOver("")}
            onDrop={(e) => {
              e.preventDefault();
              setOver("");
              const t = items.find((x) => x.id === Number(e.dataTransfer.getData("text/plain")));
              if (t) void move(t, status);
            }}
          >
            <header className={"column-head t" + i}>
              <h3>{status}</h3>
              <span className="count">{cards.length}</span>
            </header>
            <div className="column-body">
              {cards.map((t) => {
                const late = !!t.due && t.due < today && statusOf(t) !== "Done";
                return (
                  <article
                    key={t.id}
                    className={"deal task-card" + (pending === t.id ? " pending" : "")}
                    draggable={!readOnly}
                    onDragStart={(e) => {
                      e.dataTransfer.setData("text/plain", String(t.id));
                      e.dataTransfer.effectAllowed = "move";
                    }}
                    aria-busy={pending === t.id}
                  >
                    <div className="deal-top">
                      {!readOnly && <GripVertical size={14} aria-hidden className="grip" />}
                      <small>{t.ref}</small>
                      <span className={"prio " + t.priority.toLowerCase()}>{t.priority}</span>
                    </div>
                    <button className="deal-name linkish" onClick={() => onOpen(t)}>
                      {t.title}
                    </button>
                    {t.milestone_name && <small className="task-milestone">{t.milestone_name}</small>}
                    <div className="deal-foot">
                      <span className="mini-avatar" title={t.assignee || "Unassigned"} aria-hidden>
                        {t.assignee ? initials(t.assignee) : "–"}
                      </span>
                      <span className="sr-only">Assignee {t.assignee || "none"}</span>
                      {t.due ? (
                        <small className={late ? "late-text" : ""}>
                          {late ? <TriangleAlert size={12} aria-hidden /> : <CalendarClock size={12} aria-hidden />}
                          {late ? "Overdue · " : ""}
                          {dubaiDate(t.due).replace(/ \d{4}$/, "")}
                        </small>
                      ) : (
                        <small>No deadline</small>
                      )}
                      {t.subtask_total > 0 && (
                        <small title="Subtasks done">
                          <ListChecks size={12} aria-hidden /> {t.subtask_done}/{t.subtask_total}
                        </small>
                      )}
                      {t.comment_count > 0 && (
                        <small title="Comments">
                          <MessageSquare size={12} aria-hidden /> {t.comment_count}
                        </small>
                      )}
                      {!readOnly && (
                        <Menu label={"Move " + t.title + " to status"} className="move-menu" trigger={<MoveRight size={15} />}>
                          {(close) =>
                            taskStatuses
                              .filter((x) => x !== statusOf(t))
                              .map((x) => (
                                <button
                                  key={x}
                                  role="menuitem"
                                  onClick={() => {
                                    close();
                                    void move(t, x);
                                  }}
                                >
                                  Move to {x}
                                </button>
                              ))
                          }
                        </Menu>
                      )}
                    </div>
                  </article>
                );
              })}
              {!cards.length && <p className="column-empty">No tasks</p>}
            </div>
          </section>
        );
      })}
    </div>
  );
}
