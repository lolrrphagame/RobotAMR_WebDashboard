import type { BodyVelocity } from "../types";
import type { RosSample } from "../hooks/useRosRobot";

export function rosMotion(sample: RosSample | null) {
  const pair = (values?: [number, number]) =>
    values && { linear: values[0], angular: values[1] };
  return {
    requested: pair(sample?.requested ?? sample?.drive?.requested_body),
    limited: pair(sample?.drive?.limited_body),
    measured: pair(sample?.velocity),
  };
}

const stages = [
  ["requested", "Requested command"],
  ["limited", "After applicable speed limits"],
  ["measured", "Simulated measurement"],
] as const;

export function BodyVelocityTable({
  motion,
  real = false,
}: {
  motion?: Partial<Record<"requested" | "limited" | "measured", BodyVelocity>>;
  real?: boolean;
}) {
  return (
    <div className="diagnostic-table-wrap body-velocity-table">
      <table className="diagnostic-table" aria-label="Body velocity">
        <thead>
          <tr>
            <th scope="col">Motion stage</th>
            <th scope="col">Linear (m/s)</th>
            <th scope="col">Angular (rad/s)</th>
          </tr>
        </thead>
        <tbody>
          {stages.map(([stage, label]) => (
            <tr key={stage}>
              <th scope="row">{real && stage === "measured" ? "Odometry measurement" : label}</th>
              <td>{motion?.[stage]?.linear.toFixed(4) ?? "—"}</td>
              <td>{motion?.[stage]?.angular.toFixed(4) ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
