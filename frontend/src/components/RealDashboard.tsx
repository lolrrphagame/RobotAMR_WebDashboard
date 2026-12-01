import { useEffect, useState } from "react";
import { NavigationMap, type LiveLayers } from "./NavigationMap";
import type { OccupancyGrid, Pose } from "../types";
import { ThemeSelector } from "../theme/ThemeSelector";
import { OperatorSession } from "./OperatorSession";
import { useSession } from "./AuthBoundary";

type Grid = OccupancyGrid & { revision: number };
type Sample = LiveLayers & {
  state: string;
  lidar_available?: boolean;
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
  const [sample, setSample] = useState<Sample | null>(null);
  const [grid, setGrid] = useState<Grid | null>(null);
  const revision = sample?.map_revision;
  useEffect(() => {
    let disposed = false;
    let timer: number | undefined;
    let socket: WebSocket;
    function connect() {
      socket = new WebSocket(`wss://${location.host}/ws/ros`);
      socket.onmessage = (event) => {
        if (!disposed) setSample(JSON.parse(event.data) as Sample);
      };
      socket.onclose = () => {
        if (disposed) return;
        setSample(null);
        timer = window.setTimeout(connect, 1000);
      };
    }
    connect();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
      socket.close();
    };
  }, []);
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
  const mapSample = sample && sample.scan ? sample : undefined;
  const label = (v: unknown) => Array.isArray(v) ? v.map(n => Number(n).toFixed(3)).join(" / ") : "Unavailable";
  return (
    <div className="content">
      <section className="panel">
        <div className="panel-heading">
          <div><span className="eyebrow">REAL ROBOT · ROS 2 HUMBLE</span><h2>{sample?.state ?? "ROS DISCONNECTED"}</h2></div>
          <ThemeSelector />
        </div>
        <OperatorSession operator={session.role === "operator"} />
        <p>{sample?.reason ?? "Waiting for the telemetry connection"}</p>
        <p>Monitoring mode. Use RViz to set the initial pose and submit Nav2 tasks.</p>
      </section>
      {grid && mapSample ? <NavigationMap key={grid.revision} grid={grid} data={null} live={mapSample}
        selected={null} onSelect={() => {}} disabled lidar={null} />
        : <section className="panel"><h2>Map unavailable</h2></section>}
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
