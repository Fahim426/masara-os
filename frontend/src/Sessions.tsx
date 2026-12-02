import { useEffect, useState } from "react";
import { api } from "./data";
type Device = { id: string; current: boolean; seen: number; created: number };
export function Sessions({ csrf }: { csrf: string }) {
  const [devices, setDevices] = useState<Device[]>([]),
    [message, setMessage] = useState("Loading sessions…");
  useEffect(() => {
    api<Device[]>("me/sessions")
      .then((items) => {
        setDevices(items);
        setMessage("");
      })
      .catch(() => setMessage("Unable to load sessions."));
  }, []);
  async function revoke(id: string) {
    try {
      await api("me/sessions/" + id, {
        method: "DELETE",
        headers: { "X-CSRF-Token": csrf },
      });
      setDevices(devices.filter((d) => d.id !== id));
      setMessage("Session ended.");
    } catch {
      setMessage("Unable to end this session.");
    }
  }
  return (
    <>
      <p role="status">{message}</p>
      {devices.map((d) => (
        <div className="item" key={d.id}>
          <div>
            <strong>{d.current ? "Current session" : "Other session"}</strong>
            <small>Last used {new Date(d.seen * 1000).toLocaleString()}</small>
          </div>
          {!d.current && (
            <button onClick={() => revoke(d.id)}>End session</button>
          )}
        </div>
      ))}
    </>
  );
}
