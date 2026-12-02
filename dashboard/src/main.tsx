import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import type { components } from "./api";
import { canDecide } from "./review";
import { approvalStatus, filterSort } from "./queue";

type Profile = components["schemas"]["Profile"];
type Device = components["schemas"]["DeviceView"];
type Incident = components["schemas"]["IncidentView"];
type Approval = components["schemas"]["ApprovalView"];
type AuditEvent = components["schemas"]["EventView"];
type User = { username: string; role: string };
type Detail = components["schemas"]["IncidentDetail"];
type Heartbeat = components["schemas"]["HeartbeatView"];

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...init,
    signal: init?.signal
      ? AbortSignal.any([init.signal, AbortSignal.timeout(10000)])
      : AbortSignal.timeout(10000),
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(
        typeof body.detail === "string"
          ? body.detail
          : `Request failed (${response.status})`,
      ),
      { status: response.status },
    );
  }
  return response.json();
}
const time = (n: number | null) =>
  n == null ? "Not received" : new Date(n * 1000).toLocaleString();
const short = (s: string) => s.slice(0, 8);
function Json({ value }: { value: unknown }) {
  return value == null ? (
    <p className="muted">Not available.</p>
  ) : (
    <pre>{JSON.stringify(value, null, 2)}</pre>
  );
}
function Badge({ state }: { state: string }) {
  return (
    <span className={`badge ${state.toLowerCase()}`}>
      {state.replaceAll("_", " ")}
    </span>
  );
}

function Timeline({ events }: { events: AuditEvent[] }) {
  return (
    <div className="timeline">
      {events.map((event) => (
        <div key={event.id}>
          <time>
            #{event.id}
            <br />
            {time(event.at)}
          </time>
          <div>
            <strong>{event.kind.replaceAll("_", " ")}</strong>
            <details>
              <summary>Event payload</summary>
              <Json value={event.payload} />
            </details>
          </div>
        </div>
      ))}
      {!events.length && <p className="empty">No events recorded.</p>}
    </div>
  );
}
function ArtifactLinks({ detail }: { detail: Detail }) {
  const digests = [
    ...new Set(
      detail.events
        .filter((e) => e.kind === "artifacts_collected")
        .flatMap((e) => {
          const items = e.payload.artifacts;
          return Array.isArray(items)
            ? items.flatMap((a) =>
                a &&
                typeof a === "object" &&
                typeof a.sha256 === "string" &&
                /^[0-9a-f]{64}$/.test(a.sha256)
                  ? [a.sha256 as string]
                  : [],
              )
            : [];
        }),
    ),
  ];
  return digests.length ? (
    <ul className="artifacts">
      {digests.map((digest) => (
        <li key={digest}>
          <a
            href={`/api/incidents/${detail.incident.id}/artifacts/${digest}`}
            target="_blank"
            rel="noreferrer"
          >
            Open log {digest}
          </a>
        </li>
      ))}
    </ul>
  ) : (
    <p className="muted">
      No collected artifact references. Missing logs are not evidence of
      success.
    </p>
  );
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState("Devices");
  const [collapsed, setCollapsed] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const menuButton = useRef<HTMLButtonElement>(null);
  const [query, setQuery] = useState("");
  const [deviceSort, setDeviceSort] = useState("name");
  const [deviceDirection, setDeviceDirection] = useState<"asc" | "desc">("asc");
  const [incidentSort, setIncidentSort] = useState("opened");
  const [incidentDirection, setIncidentDirection] = useState<"asc" | "desc">(
    "desc",
  );
  const [queueTab, setQueueTab] = useState<"pending" | "decided" | "expired">(
    "pending",
  );
  const queueList = useRef<HTMLDivElement>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [heartbeats, setHeartbeats] = useState<Heartbeat[] | null>(null);
  const [heartbeatError, setHeartbeatError] = useState("");
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [discovered, setDiscovered] = useState<Profile[]>([]);
  const [qualificationMode, setQualificationMode] = useState(false);
  const [discoveryLoaded, setDiscoveryLoaded] = useState(false);
  const [presentVMs, setPresentVMs] = useState<string[]>([]);
  const [checkingSession, setCheckingSession] = useState(true);
  const [updatedAt, setUpdatedAt] = useState(0);
  const [syncError, setSyncError] = useState("");
  const [incidentId, setIncidentId] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [detailAt, setDetailAt] = useState(0);
  const [acknowledged, setAcknowledged] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const [review, setReview] = useState<Approval | null>(null);
  const cursor = useRef(0);
  const sessionRevision = useRef(0);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const revision = sessionRevision.current;
    try {
      const [d, i, a, stream] = await Promise.all([
        api<Device[]>("/api/devices", { signal }),
        api<Incident[]>("/api/incidents", { signal }),
        api<Approval[]>("/api/approvals", { signal }),
        api<AuditEvent[]>(`/api/events?after=${cursor.current}`, { signal }),
      ]);
      if (signal?.aborted || revision !== sessionRevision.current) return;
      setDevices(d);
      setIncidents(i);
      setApprovals(a);
      setEvents((old) =>
        [
          ...new Map(
            [...old, ...stream].map((event) => [event.id, event]),
          ).values(),
        ]
          .sort((a, b) => a.id - b.id)
          .slice(-1000),
      );
      cursor.current = Math.max(
        cursor.current,
        ...stream.map((event) => event.id),
      );
      setConnected(true);
      setUpdatedAt(Date.now());
      setSyncError("");
    } catch (e) {
      if (signal?.aborted || revision !== sessionRevision.current) return;
      setConnected(false);
      setSyncError((e as Error).message);
      if ((e as { status?: number }).status === 401) {
        setUser(null);
        setError("Session expired. Sign in again.");
      }
    }
  }, []);
  useEffect(() => {
    api<User>("/api/session")
      .then(setUser)
      .catch((e) => {
        if (e.status !== 401) setError(`Session check failed: ${e.message}`);
      })
      .finally(() => setCheckingSession(false));
  }, []);
  useEffect(() => {
    if (!user) {
      sessionRevision.current += 1;
      setDevices([]);
      setIncidents([]);
      setApprovals([]);
      setEvents([]);
      setSelected(null);
      setHeartbeats(null);
      setDetail(null);
      setIncidentId(null);
      setReview(null);
      setDiscovered([]);
      setDiscoveryLoaded(false);
      setUpdatedAt(0);
      setConnected(false);
      cursor.current = 0;
      return;
    }
    let stopped = false;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    // ponytail: polling is sufficient; no WebSocket reconnect machinery needed.
    const poll = async () => {
      await refresh(controller.signal);
      if (!stopped) timer = setTimeout(poll, 3000);
    };
    poll();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(timer);
    };
  }, [user, refresh]);
  useEffect(() => {
    if (!selected || !user) return;
    const controller = new AbortController();
    api<Heartbeat[]>(`/api/devices/${selected}/heartbeats`, {
      signal: controller.signal,
    })
      .then((value) => {
        setHeartbeats(value);
        setHeartbeatError("");
      })
      .catch((e) => {
        if (!controller.signal.aborted) setHeartbeatError(e.message);
      });
    return () => controller.abort();
  }, [selected, user, updatedAt]);
  useEffect(() => {
    if (!incidentId || !user) return;
    const controller = new AbortController();
    api<Detail>(`/api/incidents/${incidentId}`, { signal: controller.signal })
      .then((value) => {
        setDetail(value);
        setDetailError("");
        setDetailAt(Date.now());
      })
      .catch((e) => {
        if (!controller.signal.aborted) setDetailError(e.message);
      });
    return () => controller.abort();
  }, [incidentId, user, updatedAt]);
  useEffect(() => {
    if (!review) return;
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.showModal();
    dialog.current
      ?.querySelector<HTMLButtonElement>(".modal-actions button")
      ?.focus();
    return () => {
      dialog.current?.close();
      previous?.focus();
    };
  }, [review]);
  function openIncident(id: string) {
    setIncidentId(id);
    setDetail(null);
    setDetailAt(0);
    setDetailError("");
    setView("Incidents");
  }
  function openReview(approval: Approval) {
    setIncidentId(approval.incident_id);
    setDetail(null);
    setDetailAt(0);
    setDetailError("");
    setAcknowledged(false);
    setReview(approval);
  }

  async function act(fn: () => Promise<void>) {
    const revision = sessionRevision.current;
    setBusy(true);
    setError("");
    try {
      await fn();
      if (user && sessionRevision.current === revision) await refresh();
    } catch (e) {
      setError((e as Error).message);
      if ((e as { status?: number }).status === 401) setUser(null);
    } finally {
      setBusy(false);
    }
  }
  if (checkingSession)
    return (
      <main className="login">
        <h1>Resurrect</h1>
        <p role="status">Checking session…</p>
      </main>
    );
  if (!user)
    return (
      <main className="login">
        <div className="login-card">
          <h1>Resurrect</h1>
          <h2>Operator sign in</h2>
          <p className="muted">
            Use your administrator or operator account. Browser access requires
            a trusted client certificate.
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
            <div className="login-status">
              {error && (
                <div role="alert" className="error">
                  {error}
                </div>
              )}
            </div>
            <button disabled={busy}>Sign in</button>
          </form>
          <small>
            Session cookie stays in this browser. Human approval required for
            recovery mutations.
          </small>
        </div>
      </main>
    );

  const currentDevice = devices.find((d) => d.id === selected);
  const now = Date.now() / 1000;
  const pending = approvals.filter((a) => approvalStatus(a, now) === "pending");
  const queueCounts = {
    pending: pending.length,
    decided: approvals.filter((a) => approvalStatus(a, now) === "decided")
      .length,
    expired: approvals.filter((a) => approvalStatus(a, now) === "expired")
      .length,
  };
  const deviceName = (id: string) =>
    devices.find((d) => d.id === id)?.profile.name ?? id;
  const visibleDevices = filterSort(
    devices,
    query,
    (d) =>
      `${d.profile.name} ${d.id} ${d.profile.vm_id} ${d.state} ${d.profile.windows_build} ${d.profile.qualified ? "qualified" : "pending qualification"}`,
    (d) =>
      deviceSort === "name"
        ? d.profile.name
        : deviceSort === "state"
          ? d.state
          : deviceSort === "qualification"
            ? Number(d.profile.qualified)
            : deviceSort === "build"
              ? d.profile.windows_build
              : d.last_seen,
    deviceDirection,
  );
  const visibleIncidents = filterSort(
    incidents,
    query,
    (i) => `${i.id} ${deviceName(i.device_id)} ${i.stage} ${i.outcome ?? ""}`,
    (i) =>
      incidentSort === "device"
        ? deviceName(i.device_id)
        : incidentSort === "stage"
          ? i.outcome || i.stage
          : incidentSort === "verification"
            ? i.verify_count
            : i.opened_at,
    incidentDirection,
  );
  const visibleApprovals = approvals.filter(
    (a) =>
      approvalStatus(a, now) === queueTab &&
      `${a.plan.tool} ${a.plan.explanation} ${a.incident_id} ${deviceName(incidents.find((i) => i.id === a.incident_id)?.device_id ?? "")}`
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const sortHeader = (
    label: string,
    key: string,
    kind: "device" | "incident",
  ) => {
    const active = (kind === "device" ? deviceSort : incidentSort) === key;
    const direction = kind === "device" ? deviceDirection : incidentDirection;
    return (
      <th
        aria-sort={
          active ? (direction === "asc" ? "ascending" : "descending") : "none"
        }
      >
        <button
          className="sort-button"
          onClick={() => {
            if (kind === "device") {
              setDeviceSort(key);
              setDeviceDirection(
                active && direction === "asc" ? "desc" : "asc",
              );
            } else {
              setIncidentSort(key);
              setIncidentDirection(
                active && direction === "asc" ? "desc" : "asc",
              );
            }
          }}
        >
          {label}
          <span aria-hidden="true">
            {active ? (direction === "asc" ? "↑" : "↓") : "↕"}
          </span>
        </button>
      </th>
    );
  };
  const canApprove = user.role === "administrator" || user.role === "operator";
  const currentDetail = detail?.incident.id === incidentId ? detail : null;
  const reviewReady =
    !!review &&
    canDecide(
      user.role,
      review,
      currentDetail,
      Date.now() / 1000,
      connected && !detailError && Date.now() - detailAt < 10000,
    );
  const sidebarContent = (
    <>
      <div className="wordmark">Resurrect</div>
      <nav aria-label="Main navigation">
        {["Devices", "Incidents", "Approvals", "Events", "Qualification"].map(
          (item) => (
            <button
              key={item}
              aria-label={item}
              title={item}
              className={view === item ? "active" : ""}
              aria-current={view === item ? "page" : undefined}
              onClick={() => {
                setView(item);
                setQuery("");
                drawer.current?.close();
                setSelected(null);
              }}
            >
              <span className="nav-code" aria-hidden="true">
                {item.slice(0, 2)}
              </span>
              <span className="nav-label">{item}</span>
              {item === "Approvals" && pending.length > 0 && (
                <b>{pending.length}</b>
              )}
            </button>
          ),
        )}
      </nav>
      <div className="sidebar-foot">
        {connected ? "Polling every 3 seconds" : "Updates unavailable"}
        <small>
          {user.username} · {user.role}
        </small>
        <button
          className="text-button"
          onClick={() =>
            act(async () => {
              await api("/api/session", { method: "DELETE" });
              sessionRevision.current += 1;
              setUser(null);
              setEvents([]);
              setDevices([]);
              setIncidents([]);
              setApprovals([]);
              setDetail(null);
              setReview(null);
              setDiscovered([]);
              setDiscoveryLoaded(false);
              setSelected(null);
              setIncidentId(null);
              setUpdatedAt(0);
              setConnected(false);
              cursor.current = 0;
            })
          }
        >
          Sign out
        </button>
      </div>
    </>
  );
  return (
    <div className={`shell ${collapsed ? "is-collapsed" : ""}`}>
      <aside className="desktop-sidebar">{sidebarContent}</aside>
      <dialog
        id="navigation-drawer"
        ref={drawer}
        className="nav-drawer"
        aria-label="Navigation"
        onClose={() => menuButton.current?.focus()}
      >
        <button
          autoFocus
          className="secondary drawer-close"
          onClick={() => drawer.current?.close()}
        >
          Close navigation
        </button>
        {sidebarContent}
      </dialog>
      <main>
        <header className="page-header">
          <button
            ref={menuButton}
            className="secondary menu-button"
            aria-label="Toggle navigation"
            aria-controls="navigation-drawer"
            onClick={() => {
              if (window.matchMedia("(max-width: 900px)").matches)
                drawer.current?.showModal();
              else setCollapsed(!collapsed);
            }}
          >
            ☰
          </button>
          <div className="page-title">
            <h1>{currentDevice ? currentDevice.profile.name : view}</h1>
          </div>
          <label className="header-search">
            Filter {view.toLowerCase()}
            <input
              type="search"
              disabled={!!currentDevice}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Name, ID or status"
            />
          </label>
          <button
            className="secondary"
            disabled={busy}
            onClick={() => act(async () => {})}
          >
            Refresh data
          </button>
        </header>
        <div className="status-region">
          <div className="sync-status" role="status">
            {updatedAt
              ? `${connected ? "Polling every 3 seconds" : "Updates unavailable; displayed data is stale"} · Last sync ${time(updatedAt / 1000)}`
              : syncError
                ? "No data loaded. Retry with Refresh data."
                : "Loading controller data…"}
          </div>
          {syncError && (
            <p className="error" role="alert">
              Controller sync failed: {syncError}
            </p>
          )}
          {error && (
            <div className="error" role="alert">
              {error}
            </div>
          )}
        </div>
        {(view === "Devices" || view === "Qualification") && !currentDevice && (
          <>
            <div className="section-heading">
              <h2>
                {view === "Qualification"
                  ? "Host qualification"
                  : "Monitored systems"}
              </h2>
              {canApprove && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const data = await api<{
                        profiles: Profile[];
                        qualification_mode: boolean;
                        vms: { vm_id: string }[];
                      }>("/api/discovery");
                      setDiscovered(data.profiles);
                      setDiscoveryLoaded(true);
                      setPresentVMs(data.vms.map((vm) => vm.vm_id));
                      setQualificationMode(data.qualification_mode);
                    })
                  }
                >
                  Discover allowlisted VMs
                </button>
              )}
            </div>
            {view === "Qualification" && (
              <p className="notice">
                Seal qualification evidence on the host, restart the bridge,
                then discover again to synchronize. Recovery stays blocked until
                qualified.
              </p>
            )}
            <p className="table-count">
              {visibleDevices.length} of {devices.length} devices · Filter and
              sort apply to loaded records only.
            </p>
            <div className="table-wrap data-table">
              <table>
                <thead>
                  <tr>
                    {sortHeader("Device", "name", "device")}
                    {sortHeader("State", "state", "device")}
                    {sortHeader("Qualification", "qualification", "device")}
                    {sortHeader("Windows build", "build", "device")}
                    {sortHeader("Last heartbeat", "seen", "device")}
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleDevices.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <strong>{d.profile.name}</strong>
                        <small>{short(d.profile.vm_id)} · VirtualBox</small>
                      </td>
                      <td>
                        <Badge state={d.state} />
                      </td>
                      <td>
                        {d.profile.qualified
                          ? "Qualified"
                          : "Pending qualification"}
                      </td>
                      <td>{d.profile.windows_build}</td>
                      <td>{time(d.last_seen)}</td>
                      <td>
                        <button
                          className="text-button"
                          onClick={() => {
                            setHeartbeats(null);
                            setHeartbeatError("");
                            setSelected(d.id);
                          }}
                        >
                          Inspect
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!!devices.length && !visibleDevices.length && (
                <p className="empty">
                  No devices match this filter. Clear the header filter to show
                  all loaded devices.
                </p>
              )}
              {!devices.length && (
                <div className="empty">
                  <h3>No devices enrolled</h3>
                  <p>
                    Discover the allowlisted VM. Unqualified enrollment requires
                    controller qualification mode.
                  </p>
                </div>
              )}
            </div>
            {discoveryLoaded && (
              <section className="panel">
                <h2>Discovery results</h2>
                <p className="muted">
                  Qualification mode:{" "}
                  {qualificationMode ? "enabled" : "disabled"}. Point-in-time
                  discovery; discover again after bridge qualification.
                  Qualification evidence must be collected and sealed on the
                  host first.
                </p>
                {!discovered.length && (
                  <p className="empty">
                    No allowlisted profiles returned by bridge.
                  </p>
                )}
                {discovered.map((p) => {
                  const enrolled = devices.find((d) => d.id === p.device_id);
                  const sync =
                    enrolled && p.qualified && !enrolled.profile.qualified;
                  return (
                    <div className="discovery" key={p.device_id}>
                      <span>
                        {p.name} ·{" "}
                        {p.qualified ? "Qualified" : "Qualification pending"} ·{" "}
                        {presentVMs.includes(p.vm_id)
                          ? "VM present"
                          : "VM absent"}
                      </span>
                      <button
                        disabled={
                          busy ||
                          user.role !== "administrator" ||
                          !presentVMs.includes(p.vm_id) ||
                          (!p.qualified && !qualificationMode) ||
                          (!!enrolled && (!sync || !!enrolled.incident_id))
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
                          : enrolled
                            ? "Registered"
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
              <p>
                Qualification:{" "}
                <strong>
                  {currentDevice.profile.qualified
                    ? "Qualified"
                    : "Pending qualification"}
                </strong>{" "}
                · Last heartbeat {time(currentDevice.last_seen)}
              </p>
              <p>
                Boot identity: <code>{currentDevice.boot_id ?? "Unknown"}</code>{" "}
                · Sequence{" "}
                {currentDevice.last_seen == null
                  ? "Not received"
                  : currentDevice.sequence}
              </p>
              {!currentDevice.profile.qualified && (
                <p className="notice">
                  Pending bridge qualification. Monitoring and read-only
                  qualification only: recovery incidents cannot start while
                  unqualified. After host evidence is sealed and bridge
                  restarted, discover again to synchronize qualification before
                  recovery testing. Active incidents block synchronization.
                </p>
              )}
              {currentDevice.incident_id && (
                <button
                  onClick={() => {
                    setSelected(null);
                    openIncident(currentDevice.incident_id!);
                  }}
                >
                  Inspect active incident
                </button>
              )}
              <Json value={currentDevice.health} />
              <details>
                <summary>Device profile</summary>
                <Json value={currentDevice.profile} />
              </details>
            </section>
            <section className="panel">
              <h2>Accepted signed heartbeats</h2>
              <p className="muted">
                Controller accepts endpoint-authenticated, replay-checked
                telemetry. Raw signatures are not exposed by this API. Latest
                100 records.
              </p>
              <div
                className="heartbeat-region"
                tabIndex={0}
                aria-label="Heartbeat records"
              >
                {heartbeatError && (
                  <p className="error" role="alert">
                    Heartbeat fetch failed: {heartbeatError}. Previously loaded
                    records may be stale.
                  </p>
                )}
                {heartbeats === null ? (
                  <p role="status">
                    {heartbeatError
                      ? "Heartbeat data unavailable."
                      : "Loading heartbeats…"}
                  </p>
                ) : heartbeats.length ? (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Received</th>
                          <th>Sequence / boot</th>
                          <th>Agent / uptime</th>
                          <th>Health checks</th>
                        </tr>
                      </thead>
                      <tbody>
                        {heartbeats.map((h) => (
                          <tr key={h.id}>
                            <td>{time(h.received_at)}</td>
                            <td>
                              {h.payload.sequence}
                              <small>{h.payload.boot_id}</small>
                            </td>
                            <td>
                              {h.payload.agent_version}
                              <small>
                                {Math.round(h.payload.uptime_seconds)} seconds
                              </small>
                            </td>
                            <td>
                              <details>
                                <summary>Health payload</summary>
                                <Json value={h.payload.health} />
                              </details>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="empty">No telemetry received.</p>
                )}
              </div>
            </section>
          </>
        )}
        {view === "Incidents" && (
          <>
            <div className="section-heading">
              <h2>Recent incidents</h2>
              <span className="muted">Latest 100 records</span>
            </div>
            <form
              className="lookup"
              onSubmit={(e) => {
                e.preventDefault();
                openIncident(
                  String(new FormData(e.currentTarget).get("incident")),
                );
              }}
            >
              <label>
                Incident UUID
                <input
                  name="incident"
                  required
                  pattern="[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                  placeholder="00000000-0000-0000-0000-000000000000"
                />
              </label>
              <button className="secondary">Open incident</button>
            </form>
            <div className="table-wrap data-table">
              <table>
                <thead>
                  <tr>
                    {sortHeader("Incident / device", "device", "incident")}
                    {sortHeader("Stage / outcome", "stage", "incident")}
                    {sortHeader("Opened", "opened", "incident")}
                    {sortHeader("Verification", "verification", "incident")}
                  </tr>
                </thead>
                <tbody>
                  {visibleIncidents.map((i) => (
                    <tr
                      key={i.id}
                      className={incidentId === i.id ? "selected" : ""}
                    >
                      <td>
                        <button
                          className="text-button"
                          aria-pressed={incidentId === i.id}
                          onClick={() => openIncident(i.id)}
                        >
                          {short(i.id)} ·{" "}
                          {devices.find((d) => d.id === i.device_id)?.profile
                            .name ?? i.device_id}
                        </button>
                      </td>
                      <td>
                        <Badge state={i.outcome || i.stage} />
                      </td>
                      <td>{time(i.opened_at)}</td>
                      <td>{i.verify_count}/6</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!!incidents.length && !visibleIncidents.length && (
                <p className="empty">No incidents match this filter.</p>
              )}
              {!incidents.length && (
                <p className="empty">
                  {updatedAt
                    ? "No incidents recorded. Real missed heartbeats trigger detection; no simulated outage control."
                    : "Waiting for incident data."}
                </p>
              )}
            </div>
            {incidentId && (
              <section
                className="panel evidence-panel"
                aria-label="Incident detail"
                tabIndex={0}
              >
                <h2>Incident {incidentId}</h2>
                {detailError && (
                  <p className="error" role="alert">
                    Incident fetch failed: {detailError}. Displayed evidence may
                    be stale; decisions disabled.
                  </p>
                )}
                {!currentDetail ? (
                  <p className="empty" role="status">
                    {detailError
                      ? "Incident detail unavailable."
                      : "Loading full incident…"}
                  </p>
                ) : (
                  <>
                    <dl className="facts">
                      <div>
                        <dt>Stage</dt>
                        <dd>
                          <Badge state={currentDetail.incident.stage} />
                        </dd>
                      </div>
                      <div>
                        <dt>Evidence revision</dt>
                        <dd>{currentDetail.incident.evidence_revision}</dd>
                      </div>
                      <div>
                        <dt>Recovery session</dt>
                        <dd>{currentDetail.incident.session_id}</dd>
                      </div>
                      <div>
                        <dt>Outcome</dt>
                        <dd>
                          {currentDetail.incident.outcome ?? "Not closed"}
                        </dd>
                      </div>
                    </dl>
                    {currentDetail.incident.failure && (
                      <p className="error" role="alert">
                        {currentDetail.incident.failure}
                      </p>
                    )}
                    <h3>Post-repair verification</h3>
                    <p>
                      {currentDetail.incident.verify_count}/6 consecutive
                      healthy heartbeats · Closed{" "}
                      {time(currentDetail.incident.closed_at)}
                    </p>
                    <progress
                      aria-label="Healthy verification heartbeats"
                      value={currentDetail.incident.verify_count}
                      max={6}
                    />
                    <p className="muted">
                      Automatic closure requires a fresh boot identity,
                      challenge-bound health checks and six consecutive healthy
                      heartbeats. No manual success control.
                    </p>
                    <dl className="facts">
                      <div>
                        <dt>Previous boot</dt>
                        <dd>
                          {currentDetail.incident.old_boot_id ?? "Unknown"}
                        </dd>
                      </div>
                      <div>
                        <dt>Verification challenge</dt>
                        <dd>
                          {currentDetail.incident.challenge ?? "Not issued"}
                        </dd>
                      </div>
                      <div>
                        <dt>Verification started</dt>
                        <dd>{time(currentDetail.incident.verify_started)}</dd>
                      </div>
                    </dl>
                    <h3>WinPE findings / hypervisor evidence</h3>
                    <Json value={currentDetail.incident.evidence} />
                    <h3>Proposed operation</h3>
                    {currentDetail.incident.plan ? (
                      <>
                        <p>
                          <strong>
                            {currentDetail.incident.plan.tool.replaceAll(
                              "_",
                              " ",
                            )}
                          </strong>
                        </p>
                        <p>{currentDetail.incident.plan.explanation}</p>
                        <details>
                          <summary>Exact plan and parameters</summary>
                          <Json value={currentDetail.incident.plan} />
                        </details>
                      </>
                    ) : (
                      <p className="muted">No plan proposed.</p>
                    )}
                    <p className="notice">
                      The model proposes a repair from evidence. A human
                      authorizes the exact operation; the model never authorizes
                      execution or declares recovery success. Recovery boot
                      requires its own human approval.
                    </p>
                    {currentDetail.approvals.map((a) => (
                      <div className="approval-row" key={a.id}>
                        <span>
                          {a.plan.tool.replaceAll("_", " ")} ·{" "}
                          <Badge
                            state={
                              a.decision ||
                              (a.expires_at <= Date.now() / 1000
                                ? "expired"
                                : "awaiting_approval")
                            }
                          />
                          {a.actor && ` · ${a.actor} at ${time(a.decided_at)}`}
                        </span>
                        {canApprove &&
                          !a.decision &&
                          a.expires_at > Date.now() / 1000 && (
                            <button
                              disabled={busy || !connected || !!detailError}
                              onClick={() => openReview(a)}
                            >
                              Review exact operation
                            </button>
                          )}
                      </div>
                    ))}
                    {currentDetail.incident.stage === "escalated" &&
                      canApprove && (
                        <div className="reconcile">
                          <p>
                            After manual repair, Windows must be running and the
                            WinPE session closed. Reconciliation requests fresh
                            verification; it does not declare success.
                          </p>
                          <button
                            className="secondary"
                            disabled={busy || !connected || !!detailError}
                            onClick={() => {
                              if (
                                window.confirm(
                                  "Request fresh verification after manual reconciliation? Windows must be running and the WinPE session must be closed. This cannot declare recovery success.",
                                )
                              )
                                act(async () => {
                                  await api(
                                    `/api/incidents/${currentDetail.incident.id}/reconcile`,
                                    { method: "POST" },
                                  );
                                });
                            }}
                          >
                            Request verification after manual reconciliation
                          </button>
                        </div>
                      )}
                    <h3>Collected tool logs</h3>
                    <ArtifactLinks detail={currentDetail} />
                    <h3>Full persisted incident timeline</h3>
                    <Timeline events={currentDetail.events} />
                  </>
                )}
              </section>
            )}
          </>
        )}
        {view === "Approvals" && (
          <>
            <p className="notice">
              Humans approve recovery boot and repair separately. The model
              proposes; it never authorizes execution.
            </p>
            <div
              className="queue-tabs"
              role="group"
              aria-label="Approval status"
            >
              {(["pending", "decided", "expired"] as const).map((tab) => (
                <button
                  key={tab}
                  className={queueTab === tab ? "active" : ""}
                  aria-pressed={queueTab === tab}
                  onClick={() => setQueueTab(tab)}
                >
                  {tab[0].toUpperCase() + tab.slice(1)}{" "}
                  <b>{queueCounts[tab]}</b>
                </button>
              ))}
            </div>
            <div className="section-heading queue-heading">
              <h2>Operation reviews</h2>
              <span className="muted">
                <kbd>j</kbd> / <kbd>k</kbd> move · <kbd>Enter</kbd> review
              </span>
            </div>
            <div
              className="queue-list"
              ref={queueList}
              onKeyDown={(e) => {
                if (
                  review ||
                  e.altKey ||
                  e.ctrlKey ||
                  e.metaKey ||
                  !["j", "k"].includes(e.key) ||
                  (e.target as HTMLElement).closest("input, textarea, select")
                )
                  return;
                const rows = Array.from(
                  queueList.current?.querySelectorAll<HTMLButtonElement>(
                    ".queue-item",
                  ) ?? [],
                );
                if (!rows.length) return;
                e.preventDefault();
                const index = rows.indexOf(
                  document.activeElement as HTMLButtonElement,
                );
                rows[
                  Math.max(
                    0,
                    Math.min(
                      rows.length - 1,
                      index < 0 ? 0 : index + (e.key === "j" ? 1 : -1),
                    ),
                  )
                ]?.focus();
              }}
            >
              {visibleApprovals.map((a) => (
                <button
                  key={a.id}
                  className="queue-item"
                  onClick={() => openReview(a)}
                >
                  <span className="queue-operation">
                    <strong>{a.plan.tool.replaceAll("_", " ")}</strong>
                    <span>{a.plan.explanation}</span>
                    <small>
                      Incident {short(a.incident_id)} · Evidence revision{" "}
                      {a.plan.evidence_revision}
                    </small>
                  </span>
                  <span className="queue-meta">
                    <Badge
                      state={
                        a.decision ||
                        (a.expires_at <= now ? "expired" : "awaiting_approval")
                      }
                    />
                    <small>
                      {a.decision
                        ? `${a.actor ?? "Unknown actor"} · ${time(a.decided_at)}`
                        : `Expires ${time(a.expires_at)}`}
                    </small>
                    <span className="queue-open">Review exact operation ›</span>
                  </span>
                </button>
              ))}
              {!visibleApprovals.length && (
                <p className="empty">
                  {query
                    ? "No requests match this filter."
                    : `No ${queueTab} approval requests.`}
                </p>
              )}
            </div>
          </>
        )}
        {view === "Events" && (
          <section className="panel">
            <h2>Persisted events</h2>
            <p className="muted">
              Cursor replay fetches up to 500 records per poll; showing the
              latest 1,000 loaded events. Full incident timelines are available
              under Incidents.
            </p>
            <Timeline
              events={events
                .filter((e) =>
                  `${e.kind} ${e.id} ${JSON.stringify(e.payload)}`
                    .toLowerCase()
                    .includes(query.trim().toLowerCase()),
                )
                .slice()
                .reverse()}
            />
          </section>
        )}
        <footer>
          Recovery closes only after fresh Windows telemetry and health
          verification pass. Host qualification, fault injection and lab reset
          remain host-run procedures.
        </footer>
      </main>
      {review && (
        <dialog
          ref={dialog}
          aria-labelledby="review-title"
          onKeyDown={(e) => {
            if (e.key !== "Tab") return;
            const items = Array.from(
              e.currentTarget.querySelectorAll<HTMLElement>(
                'button:not(:disabled), input:not(:disabled), a[href], summary, [tabindex="0"]',
              ),
            ).filter((item) => item.getClientRects().length);
            const first = items[0],
              last = items[items.length - 1];
            if (e.shiftKey && document.activeElement === first) {
              e.preventDefault();
              last?.focus();
            } else if (!e.shiftKey && document.activeElement === last) {
              e.preventDefault();
              first?.focus();
            }
          }}
          onCancel={(e) => {
            if (busy) e.preventDefault();
            else setReview(null);
          }}
          onClose={() => setReview(null)}
        >
          <h2 id="review-title">
            Human decision: {review.plan.tool.replaceAll("_", " ")}
          </h2>
          <div
            className="review-body"
            tabIndex={0}
            aria-label="Evidence, risk and exact plan"
          >
            <p>{review.plan.explanation}</p>
            <p className="notice">
              This authorizes the exact operation and its documented return to
              Windows. Snapshot restoration discards changes since the baseline.
              The model cannot authorize this action.
            </p>
            <p>
              Incident {review.incident_id} · Expires {time(review.expires_at)}
            </p>
            <div className="review-status">
              {detailError && (
                <p className="error" role="alert">
                  Evidence fetch failed: {detailError}
                </p>
              )}
              {error && (
                <p className="error" role="alert">
                  {error}
                </p>
              )}
            </div>
            <div className="review-evidence" aria-label="Review evidence">
              {!currentDetail ? (
                <p role="status">
                  {detailError
                    ? "Evidence unavailable. Close review and retry."
                    : "Loading full incident evidence…"}
                </p>
              ) : (
                <>
                  <h3>Current incident evidence</h3>
                  <Json value={currentDetail.incident.evidence} />
                  <h3>Diagnosis and execution details</h3>
                  <Timeline
                    events={currentDetail.events.filter((e) =>
                      [
                        "diagnosis",
                        "operation_result",
                        "offline_diagnostics",
                      ].includes(e.kind),
                    )}
                  />
                  <ArtifactLinks detail={currentDetail} />
                </>
              )}
            </div>
            <h3>Exact plan</h3>
            <Json value={review.plan} />
            <p className="muted">
              Plan digest: <code>{review.digest}</code>
            </p>
          </div>
          <div className="decision-status">
            {!reviewReady ? (
              <p className="notice" role="status">
                Decision blocked until current evidence is loaded and the plan,
                session, revision and unexpired request match. Close and reopen
                if the request changed.
              </p>
            ) : (
              <p className="muted">
                Current evidence and exact plan match. Approval still requires
                your review acknowledgement.
              </p>
            )}
          </div>
          <label className="acknowledge">
            <input
              type="checkbox"
              checked={acknowledged}
              disabled={busy || !reviewReady}
              onChange={(e) => setAcknowledged(e.target.checked)}
            />
            I reviewed the evidence, exact parameters and data-loss risk.
          </label>
          <div className="modal-actions">
            <button
              autoFocus
              className="secondary"
              disabled={busy}
              onClick={() => setReview(null)}
            >
              Cancel
            </button>
            {[false, true].map((approve) => (
              <button
                key={String(approve)}
                className={approve ? "" : "danger"}
                disabled={busy || !reviewReady || (approve && !acknowledged)}
                onClick={() =>
                  act(async () => {
                    if (
                      !canDecide(
                        user.role,
                        review,
                        currentDetail,
                        Date.now() / 1000,
                        connected &&
                          !detailError &&
                          Date.now() - detailAt < 10000,
                      )
                    )
                      throw new Error(
                        "Review expired or changed. Reload the exact operation before deciding.",
                      );
                    const value: components["schemas"]["Decision"] = {
                      approve,
                      digest: review.digest,
                    };
                    await api(`/api/approvals/${review.id}/decision`, {
                      method: "POST",
                      body: JSON.stringify(value),
                    });
                    setReview(null);
                  })
                }
              >
                {approve ? "Approve exact operation" : "Deny operation"}
              </button>
            ))}
          </div>
        </dialog>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
