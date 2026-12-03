import { useCallback, useEffect, useRef, useState } from "react";
import { csrf } from "../auth";
import { useSession } from "../components/AuthBoundary";
import type { LiveLayers } from "../components/NavigationMap";
import type { OccupancyGrid, Pose, Sample } from "../types";
import { historyToSample, mergeHistory } from "../utils/telemetry";
import { placesPrefix, storedGoal, type Places } from "../utils/placesBackup";

type Pair = [number, number];
export type RosDrive = {
  state?: string;
  authority_state?: string;
  firmware_protocol_version?: string;
  uart_link_ready?: boolean;
  uart_startup_state?: string;
  uart_operational_errors?: number;
  encoder_continuity_valid?: boolean;
  stop_verified?: boolean;
  stop_reason?: string;
  fault_reason?: string;
  requested_body?: Pair;
  limited_body?: Pair;
  requested_rpm?: Pair;
  limited_rpm?: Pair;
  measured_rpm?: Pair;
  encoder_ticks?: Pair;
  pwm_duty_percent?: Pair;
};

export type RosSample = LiveLayers & {
  timestamp?: string;
  state: string;
  reason?: string;
  ready?: boolean;
  web_control?: boolean;
  web_task_active?: boolean;
  navigation_task?: {
    phase?: string;
    resume_ready?: boolean;
    resume_waiting?: string;
    resume_notice?: string;
    automatic?: boolean;
    reason?: string;
    poses?: Pose[];
    waypoint?: number;
  };
  web_result?: string;
  speed_settings?: {
    choices: { linear?: number[]; angular?: number[]; manual_default?: Pair; navigation_default?: Pair };
    mode: "manual" | "navigation";
    confirmed?: Pair;
    blocked?: string;
    message?: string;
  };
  odometry?: Pose;
  velocity?: Pair;
  requested?: Pair;
  lidar_available?: boolean;
  laser?: {
    frame: string;
    timestamp: string;
    beam_count: number;
    range_max: number;
    angle_min: number;
    angle_max: number;
    returns: Pair[];
  };
  actions?: Record<string, string>;
  progress?: Record<string, Record<string, number>>;
  drive?: RosDrive;
  map_revision?: number;
  map_name?: string;
  map_id?: string;
  legacy_home_map?: boolean;
  mode?: "navigation" | "mapping" | "teleop";
  manual_web?: boolean;
  manual_ready?: boolean;
  manual_active?: boolean;
  navigation_result?: { status: string; reason: string };
};

type Grid = OccupancyGrid & {
  revision: number;
  mapName?: string;
  mode?: RosSample["mode"];
};
type Operation =
  | "pose"
  | "navigate"
  | "route"
  | "speed"
  | "manual"
  | "manual_speed"
  | "resume"
  | "cancel"
  | "stop";
type History = Parameters<typeof historyToSample>[0];

function idleForWeb(state: RosSample | null) {
  return (
    state?.web_control === true &&
    state.drive?.stop_verified === true &&
    !state.web_task_active &&
    !Object.values(state.actions ?? {}).some((status) =>
      ["accepted", "executing", "canceling"].includes(status),
    )
  );
}

function canNavigate(state: RosSample | null) {
  return state?.web_control === true
    && (state.web_task_active === true || (idleForWeb(state) && state.ready === true));
}

export function useRosRobot(enabled: boolean) {
  const { session } = useSession();
  const operator = session.role === "operator";
  const prefix = placesPrefix(session.username);
  const socket = useRef<WebSocket | null>(null);
  const latest = useRef<RosSample | null>(null);
  const lastFrameAt = useRef(0);
  const [sample, setSample] = useState<RosSample | null>(null);
  const placesKey = sample?.map_id ? `${prefix}:${sample.map_id}` : null;
  const [savedPlaces, setPlaces] = useState<{
    key: string;
    value: Places;
  } | null>(null);
  const [placesRevision, setPlacesRevision] = useState(0);
  const places =
    savedPlaces && savedPlaces.key === placesKey
      ? savedPlaces.value
      : { home: null, route: [] };

  useEffect(() => {
    if (!placesKey) return;
    let value: Places = { home: null, route: [] };
    try {
      const legacy =
        sample?.legacy_home_map === true
          ? localStorage.getItem(prefix)
          : null;
      const stored = JSON.parse(
        localStorage.getItem(placesKey) ?? legacy ?? "null",
      );
      if (stored && Array.isArray(stored.route)) {
        value = {
          home: storedGoal(stored.home) ? stored.home : null,
          route: stored.route.filter(storedGoal).slice(0, 32),
        };
      }
    } catch {
      /* An unreadable entry starts with an empty route. */
    }
    setPlaces({ key: placesKey, value });
  }, [placesKey, prefix, sample?.legacy_home_map, placesRevision]);

  function save(value: Places) {
    if (!placesKey) return;
    setPlaces({ key: placesKey, value });
    try {
      localStorage.setItem(placesKey, JSON.stringify(value));
    } catch {
      /* Keep the draft in memory. */
    }
  }
  const [grid, setGrid] = useState<Grid | null>(null);
  const [mapError, setMapError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [connection, setConnection] = useState<
    "connecting" | "connected" | "disconnected"
  >("connecting");
  const [history, setHistory] = useState<Sample[]>([]);
  const [historyError, setHistoryError] = useState("");
  const [message, setMessage] = useState("");

  const send = useCallback(
    (type: Operation, payload: object = {}) => {
      const state = latest.current;
      if (
        !operator ||
        socket.current?.readyState !== WebSocket.OPEN ||
        Date.now() - lastFrameAt.current > 1000
      )
        return;
      if ((type === "manual" || type === "manual_speed") && !state?.manual_web)
        return;
      if (type === "cancel" && !state?.web_task_active) return;
      if (
        type === "stop" &&
        !(state?.web_control || state?.web_task_active || state?.manual_web)
      )
        return;
      if (
        type === "resume" &&
        !(state?.web_task_active && state.navigation_task?.resume_ready)
      )
        return;
      if (
        ((type === "navigate" || type === "route") && !canNavigate(state)) ||
        (type === "pose" && !idleForWeb(state)) ||
        ((type === "speed" || type === "manual_speed") &&
          (!state?.speed_settings || Boolean(state.speed_settings.blocked)))
      )
        return;
      socket.current.send(JSON.stringify({ type, csrf, ...payload }));
    },
    [operator],
  );
  const stop = useCallback(() => send("stop"), [send]);

  useEffect(() => {
    if (!enabled) return;
    let disposed = false;
    let retry: number | undefined;
    let lastMessage = Date.now();
    let backfill: AbortController | undefined;
    function connect() {
      const ws = new WebSocket(
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/ros`,
      );
      socket.current = ws;
      lastMessage = Date.now();
      ws.onopen = () => {
        backfill = new AbortController();
        const { signal } = backfill;
        fetch("/api/ros/history?format=json", { signal })
          .then(async (response) => {
            if (!response.ok) throw Error("ROS history unavailable");
            const { samples } = (await response.json()) as {
              samples: History[];
            };
            if (!signal.aborted) {
              setHistory((old) =>
                mergeHistory([...samples.map(historyToSample), ...old], "ros2"),
              );
              setHistoryError("");
            }
          })
          .catch(() => {
            if (!signal.aborted)
              setHistoryError(
                "Historical ROS 2 data unavailable. Live samples are shown.",
              );
          });
      };
      ws.onmessage = (event) => {
        if (disposed || socket.current !== ws) return;
        try {
          const packet = JSON.parse(event.data);
          if (packet.response || packet.error)
            setMessage(packet.error ?? packet.response);
          else if (typeof packet.state === "string") {
            lastMessage = Date.now();
            lastFrameAt.current = lastMessage;
            latest.current = packet;
            setSample(packet);
            setConnection("connected");
            if (packet.timestamp) {
              const drive = packet.drive as RosDrive | undefined;
              const [left, right] = drive?.measured_rpm ?? [];
              const [leftLimit, rightLimit] = drive?.limited_rpm ?? [];
              const row = historyToSample({
                timestamp: packet.timestamp,
                session_id: "ros2",
                left_actual_rpm: left,
                right_actual_rpm: right,
                left_target_rpm: leftLimit,
                right_target_rpm: rightLimit,
                left_error_rpm:
                  left != null && leftLimit != null ? leftLimit - left : null,
                right_error_rpm:
                  right != null && rightLimit != null
                    ? rightLimit - right
                    : null,
                requested_linear:
                  packet.requested?.[0] ?? drive?.requested_body?.[0],
                requested_angular:
                  packet.requested?.[1] ?? drive?.requested_body?.[1],
                limited_linear: drive?.limited_body?.[0],
                limited_angular: drive?.limited_body?.[1],
                linear_velocity: packet.velocity?.[0],
                angular_velocity: packet.velocity?.[1],
              });
              setHistory((old) => mergeHistory([...old, row], "ros2"));
            }
          }
        } catch {
          /* A malformed frame does not refresh the connection. */
        }
      };
      ws.onclose = () => {
        if (disposed || socket.current !== ws) return;
        backfill?.abort();
        latest.current = null;
        setSample(null);
        setMessage("");
        setConnection("disconnected");
        retry = window.setTimeout(connect, 1000);
      };
    }
    connect();
    const timer = window.setInterval(() => {
      const ws = socket.current;
      if (ws?.readyState !== WebSocket.OPEN) return;
      if (Date.now() - lastMessage > 1000) {
        latest.current = null;
        setSample(null);
        setConnection("disconnected");
        ws.close();
      } else if (operator && !latest.current?.manual_web)
        ws.send(JSON.stringify({ type: "keepalive", csrf }));
    }, 250);
    return () => {
      disposed = true;
      backfill?.abort();
      window.clearTimeout(retry);
      window.clearInterval(timer);
      latest.current = null;
      socket.current?.close();
      socket.current = null;
    };
  }, [enabled, operator]);

  const revision = sample?.map_revision;
  useEffect(() => {
    if (revision == null) {
      setGrid(null);
      setMapError("");
      return;
    }
    const request = new AbortController();
    setMapError("");
    fetch("/api/ros/map", { signal: request.signal })
      .then(async (response) => {
        if (!response.ok) throw Error("ROS occupancy grid unavailable");
        const next = (await response.json()) as Grid;
        if (
          !Array.isArray(next.data) ||
          next.data.length !== next.width * next.height ||
          !(next.resolution > 0)
        )
          throw Error("Invalid occupancy grid");
        if (!request.signal.aborted)
          setGrid({
            ...next,
            clearance_radius: 0.28,
            mapName: sample?.map_id,
            mode: sample?.mode,
          });
      })
      .catch((error) => {
        if (!request.signal.aborted) setMapError(String(error));
      });
    return () => request.abort();
  }, [revision, attempt, sample?.map_id, sample?.mode]);

  const web = operator && sample?.web_control === true;
  const idle = operator && idleForWeb(sample);
  return {
    sample,
    grid:
      (grid?.revision === revision && grid?.mapName === sample?.map_id) ||
      (sample?.mode === "mapping" &&
        grid?.mode === "mapping" &&
        revision != null)
        ? grid
        : null,
    mapError,
    retryMap: () => setAttempt((n) => n + 1),
    connection,
    operator,
    web,
    idle,
    canMove: operator && connection === "connected" && canNavigate(sample),
    history,
    historyError,
    message,
    send,
    stop,
    places,
    save,
    reloadPlaces: () => setPlacesRevision((value) => value + 1),
  };
}

export type RosRobot = ReturnType<typeof useRosRobot>;
