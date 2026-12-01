import { useEffect, useRef, useState } from "react";
import { NavigationMap, type LiveLayers } from "./NavigationMap";
import type { Goal, OccupancyGrid, Pose } from "../types";
import { ThemeSelector } from "../theme/ThemeSelector";
import { OperatorSession } from "./OperatorSession";
import { useSession } from "./AuthBoundary";
import { csrf } from "../auth";

type Grid = OccupancyGrid & { revision: number };
type Sample = LiveLayers & {
  state: string;
  lidar_available?: boolean;
  web_control?: boolean;
  web_task_active?: boolean;
  web_result?: string;
  nav_speed?: number;
  ready: boolean;
  reason: string;
  odometry?: Pose;
  velocity?: [number, number];
  requested?: [number, number];
  actions?: Record<string, string>;
  progress?: Record<string, Record<string, number>>;
  drive?: Record<string, unknown>;
  map_revision?: number;
};

export function RealDashboard() {
  const { session } = useSession();
  const socketRef = useRef<WebSocket | null>(null);
  const [selection, setSelection] = useState<Goal | null>(null);
  const [message, setMessage] = useState("");
  const [name, setName] = useState("");
  const storageKey = `pbl4-ros-places:${session.username}`;
  const [saved, setSaved] = useState<{home: Goal | null; route: Goal[]}>(() => {
    try {
      return JSON.parse(localStorage.getItem(storageKey) ?? "null") ?? {home: null, route: []};
    } catch {
      return {home: null, route: []};
    }
  });
  function save(next: typeof saved) {
    setSaved(next);
    try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch {}
  }
  function send(type: string, payload: object = {}) {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type, csrf, ...payload }));
    }
  }
  const [sample, setSample] = useState<Sample | null>(null);
  const [grid, setGrid] = useState<Grid | null>(null);
  const revision = sample?.map_revision;
  useEffect(() => {
    let disposed = false;
    let timer: number | undefined;
    let socket: WebSocket;
    function connect() {
      socket = new WebSocket(`wss://${location.host}/ws/ros`);
      socketRef.current = socket;
      socket.onmessage = (event) => {
        if (disposed) return;
        const packet = JSON.parse(event.data);
        if (packet.response || packet.error) setMessage(packet.error ?? packet.response);
        else setSample(packet as Sample);
      };
      socket.onclose = () => {
        if (disposed) return;
        setSample(null);
        timer = window.setTimeout(connect, 1000);
      };
    }
    connect();
    const keepalive = window.setInterval(() => {
      if (session.role === "operator") send("keepalive");
    }, 250);
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      window.clearInterval(keepalive);
      socket.close();
    };
  }, [session.role]);
  useEffect(() => {
    if (revision == null) {
      setGrid(null);
      return;
    }
    const request = new AbortController();
    fetch("/api/ros/map", { signal: request.signal })
      .then(async (response) => {
        if (!response.ok) return;
        const next = await response.json() as Grid;
        setGrid({ ...next, clearance_radius: .28 });
      }).catch(() => {});
    return () => request.abort();
  }, [revision]);
  const operator = session.role === "operator" && sample?.web_control === true;
  const idle = operator && sample?.drive?.stop_verified === true && !sample?.web_task_active;
  const canMove = idle && sample?.ready;
  const mapSample = sample && sample.scan ? sample : undefined;
  const label = (v: unknown) => Array.isArray(v) ? v.map(n => Number(n).toFixed(3)).join(" / ") : "Unavailable";
  return (
    <div className="content real-dashboard">
      <section className="panel">
        <div className="panel-heading">
          <div><span className="eyebrow">REAL ROBOT · ROS 2 HUMBLE</span><h2>{sample?.state ?? "ROS DISCONNECTED"}</h2></div>
          <ThemeSelector />
        </div>
        <OperatorSession operator={session.role === "operator"} />
        <p>{sample?.reason ?? "Waiting for the telemetry connection"}</p>
        {!operator && <p>{session.role !== "operator" ? "Observer access" : "Web motion is disabled in this Navigation launch."}</p>}
        {message && <p role="status">{message}</p>}
        {sample?.web_result && <p>Web task · {sample.web_result}</p>}
        {sample?.drive?.stop_verified === true && !sample.web_task_active && <p>STOP verified by Pi feedback</p>}
        {(operator || (session.role === "operator" && sample?.web_task_active)) && <div className="tool-group">
          <button disabled={!selection || !idle} onClick={() => send("pose", { pose: selection })}>Set initial pose</button>
          <button disabled={!selection || !canMove} onClick={() => send("navigate", { pose: selection })}>Start Navigation</button>
          <button disabled={!sample?.web_task_active} onClick={() => send("cancel")}>Cancel task</button>
          <button onClick={() => send("stop")}>Request STOP</button>
        </div>}
      </section>
      {grid && mapSample ? <NavigationMap key={grid.revision} grid={grid} data={null} live={mapSample}
        selected={selection} onSelect={setSelection} disabled={!operator} lidar={null} />
        : <section className="panel"><h2>Map unavailable</h2></section>}
      {operator && <section className="panel">
        <h2>Home and waypoints</h2>
        <div className="tool-group">
          <button disabled={!selection} onClick={() => selection && save({ ...saved, home: selection })}>Set Home</button>
          <button disabled={!saved.home || !canMove} onClick={() => send("navigate", { pose: saved.home })}>Go Home</button>
          <input aria-label="Waypoint name" maxLength={48} value={name} onChange={event => setName(event.target.value)} />
          <button disabled={!selection || !name.trim() || saved.route.length >= 32}
            onClick={() => {
              if (!selection) return;
              save({ ...saved, route: [...saved.route, { ...selection, name: name.trim() }] });
              setName("");
            }}>Add waypoint</button>
          <button disabled={!canMove || saved.route.length < 2}
            onClick={() => send("route", { poses: saved.route })}>Run route</button>
        </div>
        <ol>{saved.route.map((point, index) =>
          <li key={index}>
            <input aria-label={`Waypoint ${index + 1} name`} value={point.name} maxLength={48}
              onChange={event => save({ ...saved, route: saved.route.map((entry, i) =>
                i === index ? { ...entry, name: event.target.value } : entry) })} />
            <button disabled={index === 0} onClick={() => {
              const route = [...saved.route];
              [route[index - 1], route[index]] = [route[index], route[index - 1]];
              save({ ...saved, route });
            }}>Move up</button>
            <button disabled={!selection} onClick={() => selection && save({ ...saved, route: saved.route.map(
              (entry, i) => i === index ? { ...selection, name: entry.name } : entry) })}>Use selected pose</button>
            <button onClick={() => save({ ...saved, route: saved.route.filter((_, i) => i !== index) })}>Delete</button>
          </li>)}</ol>
        <h2>Navigation speed</h2>
        <label>Requested cap <select disabled={!canMove}
          value={sample?.nav_speed ?? ""}
          onChange={event => send("speed", { value: Number(event.target.value) })}>
          <option value="" disabled>Awaiting Nav2 cap</option>
          <option value={.045}>0.045 m/s</option><option value={.05}>0.050 m/s</option>
        </select></label>
        <p>Manual hold-to-drive is unavailable. Use the physical E-stop for emergencies.</p>
      </section>}
      <section className="panel">
        <h2>Live navigation and drive</h2>
        <a href="/api/ros/history">Download ROS 2 telemetry CSV</a>
        <dl>
          <dt>LiDAR map projection</dt><dd>{sample?.lidar_available ? "Available" : "Unavailable"}</dd>
          <dt>Camera, IMU and battery</dt><dd>Unavailable</dd>
          <dt>Nav2 actions</dt><dd>{Object.entries(sample?.actions ?? {}).map(([name, state]) => <div key={name}>{name} · {state}{Object.entries(sample?.progress?.[name] ?? {}).map(
            ([field, n]) => <span key={field}> · {field} {n.toFixed(field === "distance_m" ? 2 : 0)}</span>
          )}</div>)}</dd>
          <dt>Map pose (x / y / yaw)</dt><dd>{sample?.pose ? label([sample.pose.x, sample.pose.y, sample.pose.yaw]) : "Unavailable"}</dd>
          <dt>Odometry pose (x / y / yaw)</dt><dd>{sample?.odometry ? label([sample.odometry.x, sample.odometry.y, sample.odometry.yaw]) : "Unavailable"}</dd>
          <dt>Requested linear / angular</dt><dd>{label(sample?.requested ?? sample?.drive?.requested_body)}</dd>
          <dt>Limited linear / angular</dt><dd>{label(sample?.drive?.limited_body)}</dd>
          <dt>Odometry linear / angular</dt><dd>{label(sample?.velocity)}</dd>
          <dt>Wheel RPM requested</dt><dd>{label(sample?.drive?.requested_rpm)}</dd>
          <dt>Wheel RPM limited</dt><dd>{label(sample?.drive?.limited_rpm)}</dd>
          <dt>Wheel RPM measured</dt><dd>{label(sample?.drive?.measured_rpm)}</dd>
          <dt>Encoder ticks</dt><dd>{label(sample?.drive?.encoder_ticks)}</dd>
          <dt>Bridge</dt><dd>{String(sample?.drive?.state ?? "Unavailable")}</dd>
          <dt>Drive stop reason</dt><dd>{String(sample?.drive?.stop_reason || "Unavailable")}</dd>
        </dl>
      </section>
    </div>
  );
}
