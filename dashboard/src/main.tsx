import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import type { components } from "./api";

type Profile = components["schemas"]["Profile"];
type Device = components["schemas"]["DeviceView"];
type Incident = components["schemas"]["IncidentView"];
type Approval = components["schemas"]["ApprovalView"];
type AuditEvent = components["schemas"]["EventView"];
type User = { username: string; role: string };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${response.status})`);
  }
  return response.json();
}
const time = (n: number | null) =>
  n ? new Date(n * 1000).toLocaleTimeString() : "Not received";
const short = (s: string) => s.slice(0, 8);
function Json({ value }: { value: unknown }) {
  return <pre>{JSON.stringify(value, null, 2)}</pre>;
}
function Badge({ state }: { state: string }) {
  return (
    <span className={`badge ${state.toLowerCase()}`}>
      {state.replaceAll("_", " ")}
    </span>
  );
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState("Devices");
  const [devices, setDevices] = useState<Device[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [heartbeats, setHeartbeats] = useState<unknown[]>([]);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [discovered, setDiscovered] = useState<Profile[]>([]);
  const [qualificationMode, setQualificationMode] = useState(false);
  const [review, setReview] = useState<Approval | null>(null);
  const cursor = useRef(0);

  const refresh = useCallback(async () => {
    try {
      const [d, i, a] = await Promise.all([
        api<Device[]>("/api/devices"),
        api<Incident[]>("/api/incidents"),
        api<Approval[]>("/api/approvals"),
      ]);
      setDevices(d);
      setIncidents(i);
      setApprovals(a);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  useEffect(() => {
    api<User>("/api/session")
      .then(setUser)
      .catch(() => {});
  }, []);
  useEffect(() => {
    if (!user) return;
    let stopped = false;
    let ws: WebSocket;
    let timer: ReturnType<typeof setTimeout>;
    let refreshTimer: ReturnType<typeof setTimeout> | undefined;
    refresh();
    const connect = () => {
      ws = new WebSocket(
        `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/ws?after=${cursor.current}`,
      );
      ws.onopen = () => setConnected(true);
      ws.onmessage = (event) => {
        const value = JSON.parse(event.data);
        if (value.kind === "keepalive") return;
        cursor.current = value.id;
        setEvents((old) => [...old, value].slice(-1000));
        if (!refreshTimer)
          refreshTimer = setTimeout(() => {
            refreshTimer = undefined;
            refresh();
          }, 2000);
      };
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) timer = setTimeout(connect, 3000);
      };
      ws.onerror = () => ws.close();
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearTimeout(refreshTimer);
      ws?.close();
    };
  }, [user, refresh]);
  useEffect(() => {
    if (!selected || !user) return;
    api<unknown[]>(`/api/devices/${selected}/heartbeats`)
      .then(setHeartbeats)
      .catch((e) => setError(e.message));
  }, [selected, user, devices]);

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (!user)
    return (
      <main className="login">
        <div className="login-card">
          <div className="brand">
            R<span>↗</span>
          </div>
          <p className="eyebrow">RECOVERY CONTROL</p>
          <h1>
            Bring systems
            <br />
            back online.
          </h1>
          <p className="muted">
            Sign in to Resurrect. Every recovery needs evidence.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const data = new FormData(e.currentTarget);
              act(async () => {
                setUser(
                  await api<User>("/api/session", {
                    method: "POST",
                    body: JSON.stringify({
                      username: data.get("username"),
                      password: data.get("password"),
                    }),
                  }),
                );
              });
            }}
          >
            <label>
              Username
              <input name="username" autoComplete="username" required />
            </label>
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete="current-password"
                required
              />
            </label>
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
            <button disabled={busy}>Sign in →</button>
          </form>
          <small>Authenticated access · Audited actions</small>
        </div>
      </main>
    );

  const currentDevice = devices.find((d) => d.id === selected);
  const pending = approvals.filter(
    (a) => !a.decision && a.expires_at > Date.now() / 1000,
  );
  const active = incidents.filter((i) => !i.closed_at);
  const canApprove = user.role !== "viewer";
  return (
    <div className="shell">
      <aside>
        <div className="wordmark">
          <span className="brand small">R↗</span> Resurrect
        </div>
        <p className="eyebrow">OPERATIONS</p>
        <nav>
          {["Devices", "Incidents", "Approvals", "Audit history"].map(
            (item) => (
              <button
                key={item}
                className={view === item ? "active" : ""}
                onClick={() => {
                  setView(item);
                  setSelected(null);
                }}
              >
                {item}
                {item === "Approvals" && pending.length > 0 && (
                  <b>{pending.length}</b>
                )}
              </button>
            ),
          )}
        </nav>
        <div className="sidebar-foot">
          <span className={`dot ${connected ? "live" : ""}`} />
          {connected ? "Live event stream" : "Disconnected · retrying"}
          <small>
            {user.username} · {user.role}
          </small>
          <button
            className="text-button"
            onClick={() =>
              act(async () => {
                await api("/api/session", { method: "DELETE" });
                setUser(null);
                setEvents([]);
                cursor.current = 0;
              })
            }
          >
            Sign out
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div>
            <p className="eyebrow">WINDOWS VM RECOVERY</p>
            <h1>{currentDevice ? currentDevice.profile.name : view}</h1>
          </div>
          <span className="environment">LAB ENVIRONMENT</span>
        </header>
        {!connected && (
          <div className="notice">
            Live updates are unavailable. Displayed state may be stale.
          </div>
        )}
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <section className="stats">
          <div>
            <span>Registered devices</span>
            <strong>{devices.length}</strong>
          </div>
          <div>
            <span>Healthy</span>
            <strong className="green">
              {devices.filter((d) => d.state === "HEALTHY").length}
            </strong>
          </div>
          <div>
            <span>Open incidents</span>
            <strong>{active.length}</strong>
          </div>
          <div>
            <span>Awaiting approval</span>
            <strong className="amber">{pending.length}</strong>
          </div>
        </section>
        {view === "Devices" && !currentDevice && (
          <>
            <div className="section-heading">
              <h2>Monitored systems</h2>
              {user.role === "administrator" && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const data = await api<{
                        profiles: Profile[];
                        qualification_mode: boolean;
                      }>("/api/discovery");
                      setDiscovered(data.profiles);
                      setQualificationMode(data.qualification_mode);
                    })
                  }
                >
                  Discover allowlisted VMs
                </button>
              )}
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>State</th>
                    <th>Windows build</th>
                    <th>Last heartbeat</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {devices.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.profile.name}</strong>
                        <small>{short(d.profile.vm_id)} · VirtualBox</small>
                      </td>
                      <td>
                        <Badge state={d.state} />
                      </td>
                      <td>{d.profile.windows_build}</td>
                      <td>{time(d.last_seen)}</td>
                      <td>
                        <button
                          className="text-button"
                          onClick={() => setSelected(d.id)}
                        >
                          Inspect →
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!devices.length && (
                <div className="empty">
                  <h3>No devices enrolled</h3>
                  <p>
                    Discover the dedicated VM after it passes lab qualification.
                  </p>
                </div>
              )}
            </div>
            {discovered.length > 0 && (
              <section className="panel">
                <h2>Discovery results</h2>
                {discovered.map((p) => {
                  const enrolled = devices.find((d) => d.id === p.device_id);
                  const sync =
                    enrolled && p.qualified && !enrolled.profile.qualified;
                  return (
                    <div className="discovery" key={p.device_id}>
                      <span>
                        {p.name} ·{" "}
                        {p.qualified ? "Qualified" : "Qualification pending"}
                      </span>
                      <button
                        disabled={
                          busy ||
                          (!p.qualified && !qualificationMode) ||
                          (!!enrolled && !sync)
                        }
                        onClick={() =>
                          act(async () => {
                            await api(
                              `/api/devices/${p.device_id}/${sync ? "qualify" : "register"}`,
                              { method: "POST" },
                            );
                          })
                        }
                      >
                        {sync
                          ? "Synchronize qualification"
                          : p.qualified
                            ? "Register"
                            : "Register for qualification"}
                      </button>
                    </div>
                  );
                })}
              </section>
            )}
          </>
        )}
        {currentDevice && (
          <>
            <section className="panel">
              <div className="section-heading">
                <h2>Device health</h2>
                <Badge state={currentDevice.state} />
              </div>
              <Json value={currentDevice.health} />
              <details>
                <summary>Qualified device profile</summary>
                <Json value={currentDevice.profile} />
              </details>
            </section>
            <section className="panel">
              <h2>Recent heartbeats</h2>
              {heartbeats.length ? (
                <Json value={heartbeats.slice(0, 6)} />
              ) : (
                <p className="muted">No telemetry received.</p>
              )}
            </section>
          </>
        )}
        {view === "Incidents" && (
          <div className="incident-list">
            {incidents.map((i) => (
              <section className="panel" key={i.id}>
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">INCIDENT {short(i.id)}</p>
                    <h2>
                      {devices.find((d) => d.id === i.device_id)?.profile
                        .name || short(i.device_id)}
                    </h2>
                  </div>
                  <Badge state={i.outcome || i.stage} />
                </div>
                <div className="incident-meta">
                  <span>Opened {time(i.opened_at)}</span>
                  <span>
                    Verification {i.verify_count}/6 healthy heartbeats
                  </span>
                </div>
                {i.failure && <div className="error">{i.failure}</div>}
                {i.plan && (
                  <div className="plan-summary">
                    <strong>{i.plan.tool}</strong>
                    <p>{i.plan.explanation}</p>
                    <span className="risk">
                      HIGH RISK · Human approval required
                    </span>
                  </div>
                )}
                <details>
                  <summary>Diagnostic evidence</summary>
                  <Json value={i.evidence} />
                </details>
                <details>
                  <summary>Recovery plan</summary>
                  <Json value={i.plan} />
                </details>
                <h3>Incident timeline</h3>
                <div className="timeline">
                  {events
                    .filter((e) => e.incident_id === i.id)
                    .map((e) => (
                      <div key={e.id}>
                        <time>{time(e.at)}</time>
                        <div>
                          <strong>{e.kind.replaceAll("_", " ")}</strong>
                          <details>
                            <summary>Evidence and execution details</summary>
                            <Json value={e.payload} />
                          </details>
                        </div>
                      </div>
                    ))}
                </div>
              </section>
            ))}
            {!incidents.length && (
              <div className="empty">No incidents recorded.</div>
            )}
          </div>
        )}
        {view === "Approvals" && (
          <>
            {approvals.map((a) => (
              <section className="panel" key={a.id}>
                <div className="section-heading">
                  <h2>{a.plan.tool.replaceAll("_", " ")}</h2>
                  <Badge
                    state={
                      a.decision ||
                      (a.expires_at < Date.now() / 1000
                        ? "EXPIRED"
                        : "AWAITING_APPROVAL")
                    }
                  />
                </div>
                <p>{a.plan.explanation}</p>
                <p className="muted">
                  Incident {short(a.incident_id)} · Expires {time(a.expires_at)}{" "}
                  · Evidence revision {a.plan.evidence_revision}
                </p>
                <details>
                  <summary>Exact plan and parameters</summary>
                  <Json value={a.plan} />
                  <code>{a.digest}</code>
                </details>
                {!a.decision &&
                  a.expires_at > Date.now() / 1000 &&
                  canApprove && (
                    <button
                      disabled={busy || !connected}
                      onClick={() => setReview(a)}
                    >
                      Review decision →
                    </button>
                  )}
              </section>
            ))}
            {!approvals.length && (
              <div className="empty">No approval requests.</div>
            )}
          </>
        )}
        {view === "Audit history" && (
          <section className="panel">
            <h2>Persisted events</h2>
            <p className="muted">
              Sequence numbers preserve ordering across reconnects.
            </p>
            <div className="timeline">
              {events
                .slice()
                .reverse()
                .map((e) => (
                  <div key={e.id}>
                    <time>
                      #{e.id}
                      <br />
                      {time(e.at)}
                    </time>
                    <div>
                      <strong>{e.kind.replaceAll("_", " ")}</strong>
                      <details>
                        <summary>Event record</summary>
                        <Json value={e.payload} />
                      </details>
                    </div>
                  </div>
                ))}
            </div>
            {!events.length && <p>No events received.</p>}
          </section>
        )}
        <footer>
          Recovery closes only after fresh Windows telemetry and health
          verification pass.
        </footer>
      </main>
      {review && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="review-title"
          >
            <p className="eyebrow">HIGH-RISK OPERATION</p>
            <h2 id="review-title">
              Review {review.plan.tool.replaceAll("_", " ")}
            </h2>
            <p>{review.plan.explanation}</p>
            <details open>
              <summary>Collected evidence for this incident</summary>
              <Json
                value={
                  incidents.find((i) => i.id === review.incident_id)
                    ?.evidence ?? null
                }
              />
            </details>
            <Json value={review.plan} />
            <p className="muted">
              Approval authorizes this exact operation and its documented return
              to Windows. Snapshot restoration discards changes made since the
              baseline.
            </p>
            <div className="modal-actions">
              <button className="secondary" onClick={() => setReview(null)}>
                Cancel
              </button>
              {[false, true].map((approve) => (
                <button
                  key={String(approve)}
                  className={approve ? "" : "danger"}
                  disabled={
                    busy ||
                    !connected ||
                    (approve &&
                      !incidents.some(
                        (i) => i.id === review.incident_id && i.evidence,
                      ))
                  }
                  onClick={() =>
                    act(async () => {
                      await api(`/api/approvals/${review.id}/decision`, {
                        method: "POST",
                        body: JSON.stringify({
                          approve,
                          digest: review.digest,
                        }),
                      });
                      setReview(null);
                    })
                  }
                >
                  {approve ? "Approve operation" : "Deny"}
                </button>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
