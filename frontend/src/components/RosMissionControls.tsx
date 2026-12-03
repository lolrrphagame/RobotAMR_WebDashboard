import { Flag, Play, Save, Square, Trash2 } from "lucide-react";
import type { RosRobot } from "../hooks/useRosRobot";
import type { Goal, OccupancyGrid } from "../types";
import { useState } from "react";
import { HomeConfiguration } from "./HomeConfiguration";
import { mapCell } from "../utils/mapGeometry";

export function freeRosCell(grid: OccupancyGrid | null, target?: Goal | null) {
  if (
    !grid ||
    !target ||
    ![target.x, target.y, target.yaw].every(Number.isFinite) ||
    Math.abs(target.yaw) > Math.PI
  )
    return false;
  return mapCell(grid, target) === 0;
}

export function RosMissionStatus({ robot }: { robot: RosRobot }) {
  const state = robot.sample;
  const task = state?.navigation_task;
  const waitingForPath = state?.state !== "FAULT" && state?.reason?.startsWith("Waiting for safe path");
  const status = waitingForPath ? "Waiting for safe path"
    : state?.state === "PAUSED"
      ? task?.automatic ? "Recovering – mission retained" : "Paused – operator confirmation required"
    : state?.state === "READY" && state.navigation_result
      ? state.navigation_result.status === "succeeded" ? "Goal reached" : "Canceled"
      : state?.state === "READY" ? "Navigation ready"
        : state?.state === "RUNNING" || state?.state === "GOAL ACTIVE" ? "Navigating"
          : state?.state;
  return (
    <section className="panel nav-events">
      <div className="panel-heading">
        <h2>
          <Flag size={17} /> Active mission
        </h2>
        <span className="tag">NAV2</span>
      </div>
      <div className="nav-body">
        <p role="status" className="mission-reason">
          {task?.resume_waiting ? `Resume queued · ${task.resume_waiting}` :
            state?.reason ?? "Waiting for ROS 2 telemetry"}
        </p>
        <dl className="diagnostic-values">
          <div>
            <dt>Navigation state</dt>
            <dd data-testid="navigation-status">
              {status ?? "Unavailable"}
            </dd>
          </div>
          <div>
            <dt>Control interface</dt>
            <dd>
              {state
                ? state.web_control
                  ? "Exclusive Web Control"
                  : "RViz monitoring"
                : "Unavailable"}
            </dd>
          </div>
          <div>
            <dt>Stationary STOP</dt>
            <dd>
              {state?.drive?.stop_verified
                ? "Verified by Pi feedback"
                : "Unavailable"}
            </dd>
          </div>
          {state?.web_result && (
            <div>
              <dt>Web task</dt>
              <dd>{state.web_result}</dd>
            </div>
          )}
          {Object.entries(state?.actions ?? {}).map(([action, status]) => (
            <div key={action}>
              <dt>{action.replaceAll("_", " ")}</dt>
              <dd>
                {status}
                {Object.entries(state?.progress?.[action] ?? {}).map(
                  ([key, value]) => (
                    <small key={key}>
                      {" "}
                      · {key.replaceAll("_", " ")}{" "}
                      {value.toFixed(key === "distance_m" ? 2 : 0)}
                    </small>
                  ),
                )}
              </dd>
            </div>
          ))}
        </dl>
        {state?.navigation_result && !state.navigation_task?.phase && (
          <p role="status">
            {state.navigation_result.status} · {state.navigation_result.reason}
          </p>
        )}
        {task?.resume_notice ? <p role="status">{task.resume_notice}</p>
          : robot.message && <p role="status">{robot.message}</p>}
      </div>
    </section>
  );
}

export function RosTaskButtons({ robot }: { robot: RosRobot }) {
  const task = robot.sample?.web_task_active === true;
  const canStop =
    robot.connection === "connected" && robot.operator && (robot.web || task);
  return (
    <div className="nav-action-grid real-nav-actions">
      {task && robot.sample?.navigation_task?.phase === "paused" && !robot.sample.navigation_task.automatic && (
        <button
          className="resume-action"
          disabled={
            !robot.web ||
            robot.connection !== "connected" ||
            !robot.sample.navigation_task.resume_ready ||
            Boolean(robot.sample.navigation_task.resume_waiting)
          }
          onClick={() => robot.send("resume")}
        >
          <Play size={16} /> Resume mission
        </button>
      )}
      <button
        className="cancel-action"
        disabled={!robot.operator || !task || robot.connection !== "connected"}
        onClick={() => robot.send("cancel")}
      >
        <Square size={16} /> Cancel mission
      </button>
      <button
        className="navigation-stop"
        disabled={!canStop}
        onClick={robot.stop}
      >
        <Square size={17} fill="currentColor" /> Request STOP
      </button>
    </div>
  );
}

export function RosPlaces({
  robot,
  selected,
  select,
}: {
  robot: RosRobot;
  selected: Goal | null;
  select: (goal: Goal) => void;
}) {
  const [name, setName] = useState("");
  const { places, grid } = robot;
  const selectedFree = freeRosCell(grid, selected);
  const pose = robot.sample?.pose;
  const locked = !robot.web || robot.sample?.web_task_active === true;
  function update(index: number, point: Goal) {
    robot.save({
      ...places,
      route: places.route.map((entry, i) => (i === index ? point : entry)),
    });
  }
  return (
    <>
      <HomeConfiguration
        data={null}
        selected={selected}
        real={{
          home: places.home,
          locked,
          canSelect: selectedFree,
          canCurrent: freeRosCell(grid, pose),
          setHome: (home) => robot.save({ ...places, home }),
          current: pose,
          go:
            robot.canMove && freeRosCell(grid, places.home) && places.home
              ? () => robot.send("navigate", { pose: places.home })
              : undefined,
        }}
      />
      <section className="panel waypoint-panel">
        <div className="panel-heading">
          <h2>
            <Save size={17} /> Waypoints
          </h2>
          <span className="tag">NAV2</span>
        </div>
        <div className="nav-body">
          <button
            className="use-pose"
            disabled={!pose || locked}
            onClick={() => pose && select({ ...pose, name: "Destination" })}
          >
            Use current robot pose
          </button>
          <div className="waypoint-list">
            {places.route.map((point, index) => (
              <div className="waypoint-row ros-waypoint" key={index}>
                <div className="waypoint-info">
                  <span className="waypoint-letter">{index + 1}</span>
                  <label>
                    <input
                      aria-label={`Waypoint ${index + 1} name`}
                      value={point.name ?? ""}
                      maxLength={48}
                      disabled={locked}
                      onChange={(event) =>
                        update(index, { ...point, name: event.target.value })
                      }
                    />
                    <small>
                      {point.x.toFixed(2)}, {point.y.toFixed(2)} m ·{" "}
                      {((point.yaw * 180) / Math.PI).toFixed(0)}°
                    </small>
                  </label>
                </div>
                <div className="waypoint-buttons">
                  <button
                    disabled={locked || index === 0}
                    aria-label={`Move waypoint ${index + 1} up`}
                    onClick={() => {
                      const route = [...places.route];
                      [route[index - 1], route[index]] = [
                        route[index],
                        route[index - 1],
                      ];
                      robot.save({ ...places, route });
                    }}
                  >
                    ↑
                  </button>
                  <button
                    disabled={locked || !selectedFree}
                    aria-label={`Update waypoint ${index + 1} from selection`}
                    onClick={() =>
                      selected &&
                      update(index, { ...selected, name: point.name })
                    }
                  >
                    <Save size={14} />
                  </button>
                  <button
                    disabled={locked}
                    aria-label={`Delete waypoint ${index + 1}`}
                    onClick={() =>
                      robot.save({
                        ...places,
                        route: places.route.filter((_, i) => i !== index),
                      })
                    }
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className="goal-coordinates">
            <label>
              Waypoint name
              <input
                maxLength={48}
                value={name}
                disabled={locked}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
          </div>
          <div className="nav-action-grid">
            <button
              disabled={
                locked ||
                !selectedFree ||
                !name.trim() ||
                places.route.length >= 32
              }
              onClick={() => {
                if (!selected) return;
                robot.save({
                  ...places,
                  route: [...places.route, { ...selected, name: name.trim() }],
                });
                setName("");
              }}
            >
              <Save size={15} /> Add waypoint
            </button>
            <button
              className="primary-action"
              disabled={
                !robot.canMove ||
                places.route.length < 2 ||
                places.route.some((point) => !freeRosCell(grid, point))
              }
              onClick={() => robot.send("route", { poses: places.route })}
            >
              <Play size={15} /> Run route
            </button>
          </div>
          <p className="muted">
            Select a free cell in Navigation or use the current AMCL pose. Saved
            routes execute through NavigateThroughPoses.
          </p>
        </div>
      </section>
    </>
  );
}
