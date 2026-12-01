import { expect, test } from "@playwright/test";

test("real monitor uses rotated map coordinates", async ({ page }) => {
  await page.route("**/api/health", route => route.fulfill({ json: { simulation: false } }));
  await page.route("**/api/ros/map", route => route.fulfill({ json: {
    width: 2, height: 2, resolution: .5, origin: { x: -2, y: 3, yaw: Math.PI / 2 },
    data: [0, 100, -1, 0], revision: 1,
  } }));
  await page.routeWebSocket("**/ws/ros", socket => {
    socket.send(JSON.stringify({
      state: "NAVIGATION NOT READY",
      reason: "Stationary test",
      pose: { x: -2.5, y: 3.5, yaw: Math.PI / 2 },
      scan: [[-2.25, 3.75]], global_plan: [], local_plan: [],
      map_revision: 1, lidar_available: true,
    }));
  });
  await page.goto("/navigation");
  await expect(page.getByRole("heading", { name: "NAVIGATION NOT READY" })).toBeVisible();
  await expect(page.getByTestId("real-robot")).toHaveAttribute("transform", "translate(-2.5 -3.5) rotate(-90)");
  await expect(page.locator('g[transform="translate(-2 -3) rotate(-90) scale(0.5)"]')).toBeVisible();
  await expect(page.getByTestId("real-lidar-overlay").locator("circle")).toHaveAttribute("cy", "-3.75");
  await expect(page.getByRole("button", { name: "Destination" })).toHaveCount(0);
});
