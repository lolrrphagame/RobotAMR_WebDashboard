import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Sample } from "../types";
import { withHistoryGaps } from "../utils/telemetry";
export function RpmChart({
  history,
  motor,
  windowLabel = "Last 15 seconds",
  real = false,
}: {
  history: Sample[];
  motor: "left" | "right";
  windowLabel?: string;
  real?: boolean;
}) {
  const color = motor === "left" ? "var(--chart-left)" : "var(--chart-right)";
  return (
    <section className="panel chart-panel">
      <div className="panel-heading">
        <div>
          <span className="eyebrow">
            WHEEL SPEED / {motor === "left" ? "M1" : "M2"}
          </span>
          <h2>{motor === "left" ? "Left" : "Right"} motor response</h2>
        </div>
        <span className="unit">RPM</span>
      </div>
      <div className="chart-legend">
        <span>
          <i style={{ background: color }} />
          {real ? "Measured RPM" : "Actual RPM"}
        </span>
        <span>
          <i className="dashed" />
          {real ? "Limited RPM" : "Target RPM"}
        </span>
        <span className="chart-window-label">{windowLabel}</span>
      </div>
      <div className="chart">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={withHistoryGaps(history)}
            margin={{ top: 12, right: 10, left: -22, bottom: 0 }}
          >
            <CartesianGrid
              stroke="var(--chart-grid)"
              strokeDasharray="3 5"
              vertical={false}
            />
            <XAxis
              dataKey="time"
              minTickGap={75}
              stroke="var(--chart-axis)"
              tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              domain={real ? [-16, 16] : [-45, 45]}
              ticks={real ? [-15, -10, -5, 0, 5, 10, 15] : [-40, -20, 0, 20, 40]}
              stroke="var(--chart-axis)"
              tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              position={{ y: 0 }}
              cursor={{ stroke: "var(--chart-axis)", strokeDasharray: "3 3" }}
              labelStyle={{ color: "var(--text-primary)" }}
              contentStyle={{
                background: "var(--chart-tooltip)",
                border: "1px solid var(--chart-tooltip-border)",
                borderRadius: 10,
              }}
            />
            <Line
              name={real ? "Limited RPM" : "Target RPM"}
              type="monotone"
              dataKey={`${motor}Target`}
              stroke="var(--chart-target)"
              strokeDasharray="5 5"
              dot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
            <Line
              name={real ? "Measured RPM" : "Actual RPM"}
              type="monotone"
              dataKey={`${motor}Actual`}
              stroke={color}
              strokeWidth={2.5}
              dot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </section>
  );
}
