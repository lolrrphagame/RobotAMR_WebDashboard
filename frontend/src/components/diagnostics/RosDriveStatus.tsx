import type { RosSample } from "../../hooks/useRosRobot";

export function RosDriveStatus({ sample }: { sample: RosSample | null }) {
  const drive = sample?.drive;
  return (
    <section className="panel">
      <div className="panel-heading">
        <h2>Motor Bridge &amp; UART</h2>
        <span className="tag">ROS 2</span>
      </div>
      <dl className="diagnostic-values integration-status">
        <div>
          <dt>Navigation</dt>
          <dd>{sample?.state ?? "Unavailable"}</dd>
        </div>
        <div>
          <dt>Bridge</dt>
          <dd>{drive?.state ?? "Unavailable"}</dd>
        </div>
        <div>
          <dt>Control authority</dt>
          <dd>{drive?.authority_state ?? "Unavailable"}</dd>
        </div>
        <div>
          <dt>UART</dt>
          <dd>
            {drive?.uart_link_ready == null
              ? "Unavailable"
              : drive.uart_link_ready
                ? "Linked"
                : "Not ready"}
            {drive?.uart_startup_state && ` · ${drive.uart_startup_state}`}
          </dd>
        </div>
        <div>
          <dt>Firmware protocol</dt>
          <dd>{drive?.firmware_protocol_version ?? "Unavailable"}</dd>
        </div>
        <div>
          <dt>UART errors</dt>
          <dd>{drive?.uart_operational_errors ?? "Unavailable"}</dd>
        </div>
        <div>
          <dt>Encoder continuity</dt>
          <dd>
            {drive?.encoder_continuity_valid == null
              ? "Unavailable"
              : drive.encoder_continuity_valid
                ? "Valid"
                : "Invalid"}
          </dd>
        </div>
        <div>
          <dt>STOP feedback</dt>
          <dd>{drive?.stop_verified ? "Verified" : "Unavailable"}</dd>
        </div>
        {drive?.stop_reason && (
          <div>
            <dt>Last STOP reason</dt>
            <dd>{drive.stop_reason}</dd>
          </div>
        )}
        {drive?.fault_reason && (
          <div>
            <dt>Fault</dt>
            <dd>{drive.fault_reason}</dd>
          </div>
        )}
      </dl>
    </section>
  );
}
