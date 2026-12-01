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

test("map selection alone sends no motion and a named route uses the native request", async ({ page }) => {
  const operations: Record<string, unknown>[] = [];
  await page.route("**/api/health", route => route.fulfill({ json: { simulation: false } }));
  await page.route("**/api/ros/map", route => route.fulfill({ json: {
    width: 20, height: 20, resolution: .1, origin: { x: -2, y: 3, yaw: Math.PI / 2 },
    data: Array(400).fill(0), revision: 1,
  } }));
  await page.routeWebSocket("**/ws/ros", socket => {
    socket.onMessage(message => {
      const request = JSON.parse(String(message));
      if (request.type !== "keepalive") operations.push(request);
    });
    socket.send(JSON.stringify({
      state: "READY", ready: true, web_control: true,
      drive: { stop_verified: true }, pose: { x: -2.6, y: 3.7, yaw: 0 },
      scan: [], global_plan: [], local_plan: [], map_revision: 1,
    }));
  });
  await page.goto("/navigation");
  await page.getByRole("button", { name: "Destination" }).click();
  const map = page.getByTestId("navigation-map");
  async function selectPoint(x: number, y: number) {
    await map.scrollIntoViewIfNeeded();
    await map.evaluate((element, target) => {
      const matrix = (element as unknown as SVGSVGElement).getScreenCTM()!;
      const rendered = new DOMPoint(target.x, -target.y).matrixTransform(matrix);
      window.scrollBy(0, rendered.y - window.innerHeight / 2);
    }, { x, y });
    const point = await map.evaluate((element, target) => {
      const matrix = (element as unknown as SVGSVGElement).getScreenCTM()!;
      const rendered = new DOMPoint(target.x, -target.y).matrixTransform(matrix);
      return { x: rendered.x, y: rendered.y };
    }, { x, y });
    await page.mouse.click(point.x, point.y);
  }
  await selectPoint(-2.5, 3.4);
  await expect(page.getByRole("button", { name: "Start Navigation" })).toBeEnabled();
  expect(operations).toHaveLength(0);
  await page.getByRole("button", { name: "Set initial pose" }).click();
  await expect.poll(() => operations[0]?.type).toBe("pose");
  await page.getByRole("button", { name: "Set Home" }).click();
  await page.getByRole("button", { name: "Go Home" }).click();
  await expect.poll(() => operations[1]?.type).toBe("navigate");
  await page.getByRole("textbox", { name: "Waypoint name", exact: true }).fill("First");
  await page.getByRole("button", { name: "Add waypoint" }).click();
  await selectPoint(-2.9, 3.8);
  await page.getByRole("textbox", { name: "Waypoint name", exact: true }).fill("Second");
  await page.getByRole("button", { name: "Add waypoint" }).click();
  await page.getByRole("button", { name: "Run route" }).click();
  await expect.poll(() => operations[2]?.type).toBe("route");
  expect(operations[2].poses).toEqual([
    expect.objectContaining({ x: -2.5, y: 3.4 }),
    expect.objectContaining({ x: -2.9, y: 3.8 }),
  ]);
});
