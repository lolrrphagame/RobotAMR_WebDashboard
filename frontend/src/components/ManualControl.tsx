import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Square,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { RosRobot } from "../hooks/useRosRobot";
import type { Command, MotionAuthority } from "../types";
export function ManualControl({
  connected,
  authority,
  wheelLimit,
  readOnly = false,
  send,
  stop,
  release: releaseInput,
  real = false,
  robot,
}: {
  connected: boolean;
  authority?: MotionAuthority;
  wheelLimit?: number;
  readOnly?: boolean;
  real?: boolean;
  robot?: RosRobot;
  send: (c: Command) => void;
  stop: () => void;
  release: () => void;
}) {
  const [linear, setLinear] = useState(0.12);
  const [angular, setAngular] = useState(0.6);
  const [active, setActive] = useState("");
  const held = useRef("");
  const pulse = useRef<number | undefined>(undefined);
  const rosSend = robot?.send;
  const manual = real && robot?.sample?.manual_web === true;
  const canDrive =
    connected &&
    !readOnly &&
    (real
      ? manual && (robot?.sample?.manual_ready || !!active)
      : authority !== "AUTONOMOUS");
  const release = useCallback(() => {
    if (!held.current) return;
    held.current = "";
    setActive("");
    window.clearInterval(pulse.current);
    if (real) rosSend?.("manual", { phase: "stop" });
    else releaseInput();
  }, [real, releaseInput, rosSend]);

  const start = useCallback(
    (id: string, v: number, w: number) => {
      if (!canDrive || held.current) return;
      held.current = id;
      setActive(id);
      if (real) {
        rosSend?.("manual", { phase: "start", direction: id });
        pulse.current = window.setInterval(
          () => rosSend?.("manual", { phase: "hold" }),
          100,
        );
      } else {
        send({ type: "control", linear: v, angular: w });
      }
    },
    [canDrive, real, rosSend, send],
  );

  useEffect(() => {
    if (!canDrive) release();
  }, [canDrive, release]);
  useEffect(() => {
    const keys: Record<string, string> = {
      KeyW: "forward",
      KeyS: "backward",
      KeyA: "left",
      KeyD: "right",
    };
    const down = (event: KeyboardEvent) => {
      if (
        event.target instanceof HTMLElement &&
        event.target.closest("input,select,textarea,[contenteditable]")
      )
        return;
      if (event.code === "Space" && (real || !(event.target instanceof HTMLButtonElement))) {
        event.preventDefault();
        release();
        stop();
      } else if (real && !event.repeat && keys[event.code]) {
        event.preventDefault();
        start(keys[event.code], 0, 0);
      }
    };
    const up = (event: KeyboardEvent) => {
      if (keys[event.code] === held.current) release();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [real, release, start, stop]);
  useEffect(() => {
    window.addEventListener("pointerup", release);
    window.addEventListener("pointercancel", release);
    window.addEventListener("blur", release);
    window.addEventListener("pagehide", release);
    document.addEventListener("visibilitychange", release);
    return () => {
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      window.removeEventListener("blur", release);
      window.removeEventListener("pagehide", release);
      document.removeEventListener("visibilitychange", release);
      release();
    };
  }, [release]);
  const buttons = [
    { id: "forward", label: "Forward", Icon: ArrowUp, v: linear, w: 0 },
    { id: "left", label: "Rotate left", Icon: ArrowLeft, v: 0, w: angular },
    { id: "right", label: "Rotate right", Icon: ArrowRight, v: 0, w: -angular },
    { id: "backward", label: "Backward", Icon: ArrowDown, v: -linear, w: 0 },
  ];

  return (
    <section className="panel control-panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">
            {real ? "REAL ROBOT" : "SIMULATED TELEOPERATION"}
          </span>
          <h2>Manual control</h2>
        </div>
        <span className="tag">
          {real && !manual ? "UNAVAILABLE" : "HOLD TO DRIVE"}
        </span>
      </div>
      <p className="muted">
        {real && !manual
          ? "Manual motion is unavailable in this operating mode."
          : real
            ? "Hold W, A, S, D or a direction button. Release to stop."
            : "Press and hold a direction. Release to stop. Speed sliders apply to manual driving."}
      </p>
      <div className="dpad">
        {buttons.map(({ id, label, Icon, v, w }) => (
          <button
            key={id}
            className={`drive ${id} ${active === id ? "active" : ""}`}
            aria-label={label}
            disabled={!canDrive}
            onContextMenu={(e) => e.preventDefault()}
            onPointerDown={(e) => {
              if (e.button !== 0) return;
              e.preventDefault();
              e.currentTarget.setPointerCapture(e.pointerId);
              start(id, v, w);
            }}
            onPointerUp={release}
            onPointerCancel={release}
            onLostPointerCapture={release}
            onKeyDown={(e) => {
              if ((e.key === "Enter" || (!real && e.key === " ")) && !e.repeat) {
                e.preventDefault();
                start(id, v, w);
              }
            }}
            onKeyUp={release}
            onBlur={release}
          >
            <Icon size={24} />
          </button>
        ))}
        <button
          className="stop"
          disabled={(real && !manual) || !connected || readOnly}
          onClick={() => {
            release();
            stop();
          }}
          aria-label={
            real
              ? manual
                ? "Manual STOP"
                : "Manual STOP unavailable"
              : "Stop simulated robot"
          }
        >
          <Square size={16} fill="currentColor" />
          STOP
        </button>
      </div>
      {manual && robot?.sample?.speed_settings?.confirmed && (
        <p className="safety-note">
          Manual cap {robot.sample.speed_settings.confirmed[0].toFixed(3)} m/s
          · turn {robot.sample.speed_settings.confirmed[1].toFixed(2)} rad/s
        </p>
      )}
      {manual && (
        <p className="muted">
          Left {robot?.sample?.drive?.measured_rpm?.[0]?.toFixed(1) ?? "—"} RPM
          · Right {robot?.sample?.drive?.measured_rpm?.[1]?.toFixed(1) ?? "—"}{" "}
          RPM
        </p>
      )}
      {!real && (
        <>
          <label className="slider-label" htmlFor="linear">
            Linear speed{" "}
            <strong>
              {real ? (
                "Unavailable"
              ) : (
                <>
                  {linear.toFixed(2)} <small>m/s</small>
                </>
              )}
            </strong>
          </label>
          <input
            id="linear"
            type="range"
            min="0.02"
            max="0.18"
            step="0.01"
            value={real ? 0.02 : linear}
            aria-valuetext={real ? "Unavailable" : undefined}
            disabled={!canDrive}
            onChange={(e) => {
              release();
              setLinear(Number(e.target.value));
            }}
          />
          {!real && (
            <div className="range-ticks">
              <span>0.02 m/s</span>
              <span>0.18 m/s</span>
            </div>
          )}
          <label className="slider-label" htmlFor="angular">
            Angular speed{" "}
            <strong>
              {real ? (
                "Unavailable"
              ) : (
                <>
                  {angular.toFixed(1)} <small>rad/s</small>
                </>
              )}
            </strong>
          </label>
          <input
            id="angular"
            type="range"
            min="0.2"
            max="1.2"
            step="0.1"
            value={real ? 0.2 : angular}
            aria-valuetext={real ? "Unavailable" : undefined}
            disabled={!canDrive}
            onChange={(e) => {
              release();
              setAngular(Number(e.target.value));
            }}
          />
          {!real && (
            <>
              <div className="range-ticks">
                <span>0.2 rad/s</span>
                <span>1.2 rad/s</span>
              </div>
              <div className="safety-note">
                <span className="status-dot" />
                {wheelLimit === undefined
                  ? "Wheel limit unavailable"
                  : `${wheelLimit} RPM wheel limit`}{" "}
                · simulation only
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
