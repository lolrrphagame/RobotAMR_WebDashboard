import type { OccupancyGrid, Pose } from "../types";

type Point = Pick<Pose, "x" | "y">;

export function mapToSvg({ x, y }: Point): Point {
  return { x, y: -y };
}

export function screenToMap(x: number, y: number, matrix: DOMMatrix): Point {
  return mapToSvg(new DOMPoint(x, y).matrixTransform(matrix.inverse()));
}

export function mapCell(grid: OccupancyGrid, point: Point): number | undefined {
  const dx = point.x - grid.origin.x;
  const dy = point.y - grid.origin.y;
  const c = Math.cos(grid.origin.yaw);
  const s = Math.sin(grid.origin.yaw);
  const col = Math.floor((dx * c + dy * s) / grid.resolution);
  const row = Math.floor((-dx * s + dy * c) / grid.resolution);
  if (col >= 0 && col < grid.width && row >= 0 && row < grid.height) {
    return grid.data[row * grid.width + col];
  }
}

export function mapPoseTransform(pose: Pose): string {
  const { x, y } = mapToSvg(pose);
  return `translate(${x} ${y}) rotate(${(-pose.yaw * 180) / Math.PI})`;
}
