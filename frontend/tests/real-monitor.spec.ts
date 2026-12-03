import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { join } from "node:path";

const drive = {
  stop_verified: true,
  state: "READY",
  authority_state: "OWNED",
  uart_link_ready: true,
  encoder_ticks: [1042, -2048],
  measured_rpm: [5.5, 6.2],
  requested_rpm: [7.9, 8],
  limited_rpm: [7, 7.2],
  encoder_continuity_valid: true,
};

async function mockRobot(
  page: Page,
  options: { web?: boolean; observer?: boolean; mapping?: boolean } = {},
) {
  const operations: Record<string, unknown>[] = [];
  const simulationRequests: string[] = [];
  let publishing = true;
  let active = false;
  let paused: boolean | null = null;
  let automatic = false;
  let taskGoal: { x: number; y: number; yaw: number } | null = null;
  let speed = [options.mapping ? 0.045 : 0.05, 0.25];
  let mapName = "amr_home_trial_01";
  let mapId = "home-fixture";
  const state = options.web ? "READY" : "NAVIGATION NOT READY";
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (/^\/api\/(map|missions|diagnostics|motion)/.test(path))
      simulationRequests.push(path);
  });
  page.on("websocket", (socket) => {
    if (/\/ws\/(telemetry|sensors)$/.test(socket.url()))
      simulationRequests.push(socket.url());
  });
  if (options.observer) {
    await page.route("**/api/auth/session", (route) =>
      route.fulfill({
        json: {
          authenticated: true,
          role: "observer",
          username: "observer",
          mode: "lan",
          csrf: "fixture",
        },
      }),
    );
  }
  await page.route("**/api/health", (route) =>
    route.fulfill({ json: { simulation: false } }),
  );
  await page.route("**/api/ros/map", (route) =>
    route.fulfill({
      json: {
        width: 20,
        height: 20,
        resolution: 0.1,
        origin: { x: -2, y: 3, yaw: Math.PI / 2 },
        data: Array.from({ length: 400 }, (_, i) => (i === 0 ? 100 : 0)),
        revision: 1,
      },
    }),
  );
  await page.route("**/api/ros/history*", (route) =>
    route.request().url().includes("?format=json")
      ? route.fulfill({
          json: {
            samples: [
              {
                timestamp: new Date(Date.now() - 1000).toISOString(),
                session_id: "ros2",
                left_actual_rpm: 5.5,
              },
            ],
          },
        })
      : route.fulfill({
          contentType: "text/csv",
          body: "timestamp,source\n2026-12-02T16:00:00Z,ros2\n",
        }),
  );
  await page.routeWebSocket("**/ws/ros", (socket) => {
    const publish = () => {
      if (!publishing) return;
      socket.send(
        JSON.stringify({
          timestamp: new Date().toISOString(),
          state: options.mapping
            ? "MAPPING"
            : paused === null
              ? state
              : "PAUSED",
          mode: options.mapping ? "mapping" : "navigation",
          manual_web: options.mapping ?? false,
          manual_ready: options.mapping ?? false,
          speed_settings: {
            mode: options.mapping ? "manual" : "navigation",
            confirmed: speed,
            choices: {
              linear: [0.045, 0.05],
              angular: [0.20, 0.25],
              navigation_default: [0.05, 0.25],
              manual_default: [0.045, 0.25],
            },
          },
          ready: (options.web ?? false) && paused === null,
          navigation_task:
            paused === null && !taskGoal
              ? undefined
              : {
                  phase: paused === null ? "running" : "paused",
                  resume_ready: paused,
                  automatic,
                  poses: taskGoal ? [taskGoal] : undefined,
                  waypoint: 1,
                },
          web_control: options.web ?? false,
          reason: "Stationary test",
          pose: { x: -2.5, y: 3.5, yaw: Math.PI / 2 },
          odometry: { x: 0.115, y: 0.02, yaw: 0.3 },
          velocity: [0.042, 0.027],
          drive,
          scan: [[-2.25, 3.75]],
          global_plan: [
            [-2.5, 3.5],
            [-2.8, 3.8],
          ],
          paths_stale: paused !== null,
          local_plan: [
            [-2.5, 3.5],
            [-2.55, 3.6],
          ],
          map_revision: 1,
          map_name: options.mapping ? undefined : mapName,
          map_id: options.mapping ? undefined : mapId,
          legacy_home_map: mapId === "home-fixture",
          lidar_available: true,
          laser: {
            frame: "laser_frame",
            timestamp: new Date().toISOString(),
            range_max: 12,
            beam_count: 720,
            angle_min: -Math.PI,
            angle_max: Math.PI,
            returns: [
              [0, 1],
              [1, 2],
            ],
          },
          actions: { navigate_to_pose: active ? "executing" : "succeeded" },
          web_task_active: active,
        }),
      );
    };
    socket.onMessage((message) => {
      const request = JSON.parse(String(message));
      if (request.type !== "keepalive") operations.push(request);
      if (request.type === "speed" || request.type === "manual_speed") {
        speed = request.restore ? [options.mapping ? 0.045 : 0.05, 0.25]
          : [request.linear, request.angular];
        publish();
      }
    });
    publish();
    const timer = setInterval(publish, 200);
    socket.onClose(() => clearInterval(timer));
  });
  return {
    operations,
    simulationRequests,
    selectMap: (name: string, id: string) => {
      mapName = name;
      mapId = id;
    },
    disconnect: () => {
      publishing = false;
    },
    acceptGoal: (goal: typeof taskGoal) => {
      active = Boolean(goal);
      taskGoal = goal;
      paused = null;
    },
    pause: (canResume: boolean, recoversAutomatically = false) => {
      active = true;
      paused = canResume;
      automatic = recoversAutomatically;
    },
  };
}

async function clickMap(page: Page, x: number, y: number) {
  const map = page.getByTestId("navigation-map");
  await map.scrollIntoViewIfNeeded();
  await map.evaluate(
    (element, target) => {
      const matrix = (element as unknown as SVGSVGElement).getScreenCTM()!;
      const rendered = new DOMPoint(target.x, -target.y).matrixTransform(
        matrix,
      );
      window.scrollBy(0, rendered.y - window.innerHeight / 2);
    },
    { x, y },
  );
  const point = await map.evaluate(
    (element, target) => {
      const matrix = (element as unknown as SVGSVGElement).getScreenCTM()!;
      const rendered = new DOMPoint(target.x, -target.y).matrixTransform(
        matrix,
      );
      return { x: rendered.x, y: rendered.y };
    },
    { x, y },
  );
  await page.mouse.click(point.x, point.y);
}
const nav = (page: Page, name: string) =>
  page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name, exact: true });

test("moves browser places to a new origin without mixing maps or overwriting data", async ({ page }) => {
  const firstMap = "a".repeat(64);
  const secondMap = "b".repeat(64);
  const key = `pbl4-ros-places:local-developer:${firstMap}`;
  const fixture = await mockRobot(page, { web: true });
  fixture.selectMap("first-map", firstMap);
  await page.goto("/settings");
  await page.evaluate((key) => {
    localStorage.setItem(key, JSON.stringify({ home: null, route: [{ x: -2.5, y: 3.4, yaw: 0, name: "Only first map" }] }));
    localStorage.setItem("pbl4-ros-places:other-user", JSON.stringify({ home: null, route: [] }));
  }, key);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export browser backup" }).click();
  const backup = await (await download).path();
  expect(backup).not.toBeNull();

  await page.goto("http://localhost:15173/settings");
  expect(await page.evaluate((key) => localStorage.getItem(key), key)).toBeNull();
  await page.getByLabel("Import browser backup").setInputFiles(backup!);
  await expect(page.getByText("Imported 1 map entries. Kept 0 existing entries.")).toBeVisible();
  await nav(page, "Navigation").click();
  await expect(page.getByRole("textbox", { name: "Waypoint 1 name" })).toHaveValue("Only first map");
  fixture.selectMap("second-map", secondMap);
  await expect(page.getByRole("textbox", { name: "Waypoint 1 name" })).toHaveCount(0);

  await nav(page, "Settings").click();
  await page.evaluate((key) => localStorage.setItem(key, '{"home":null,"route":[]}'), key);
  await page.getByLabel("Import browser backup").setInputFiles(backup!);
  await expect(page.getByText("Imported 0 map entries. Kept 1 existing entries.")).toBeVisible();
  expect(await page.evaluate((key) => localStorage.getItem(key), key)).toBe('{"home":null,"route":[]}');
});

test("real observer uses Phase 5E.2 navigation with rotated map, scan and no motion controls", async ({
  page,
}) => {
  const fixture = await mockRobot(page, { observer: true, web: true });
  await page.goto("/navigation");
  await expect(
    page.getByRole("heading", { name: "Navigation", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Read-only observer")).toBeVisible();
  await expect(page.getByTestId("real-robot")).toHaveAttribute(
    "transform",
    "translate(-2.5 -3.5) rotate(-90)",
  );
  await expect(
    page.locator('g[transform="translate(-2 -3) rotate(-90) scale(0.1)"]'),
  ).toBeVisible();
  await expect(
    page.getByTestId("real-lidar-overlay").locator("circle"),
  ).toHaveAttribute("cy", "-3.75");
  await expect(page.getByText("Real AMR", { exact: true })).toBeVisible();
  await expect(page.getByText(/0\.10 m \/ cell/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Destination", exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Start navigation" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Request STOP" }),
  ).toBeDisabled();
  expect(fixture.operations).toHaveLength(0);
  expect(fixture.simulationRequests).toHaveLength(0);
});

test("exclusive Web Control uses native requests for poses, Home, routes, Resume, Cancel and STOP", async ({
  page,
}) => {
  const fixture = await mockRobot(page, { web: true });
  const operations = fixture.operations;
  await page.goto("/navigation");
  await page.getByRole("button", { name: "Destination", exact: true }).click();
  await clickMap(page, -2.5, 3.4);
  await page.getByRole("slider", { name: "Target heading" }).focus();
  await page.keyboard.press("End");
  await expect(
    page.getByRole("button", { name: "Start navigation" }),
  ).toBeEnabled();
  expect(operations).toHaveLength(0);
  await page.getByRole("button", { name: "Set initial pose" }).click();
  await expect.poll(() => operations[0]?.type).toBe("pose");
  expect(operations[0].pose).toMatchObject({ yaw: Math.PI });
  await page.getByRole("button", { name: "Start navigation" }).click();
  await expect.poll(() => operations[1]?.type).toBe("navigate");
  await page.getByRole("button", { name: "Set Selected as Home" }).click();
  await expect(page.getByTestId("home-marker")).toBeVisible();
  await page.getByRole("button", { name: "Go Home" }).click();
  await expect.poll(() => operations[2]?.type).toBe("navigate");
  await page
    .getByRole("textbox", { name: "Waypoint name", exact: true })
    .fill("First");
  await page.getByRole("button", { name: "Add waypoint" }).click();
  await clickMap(page, -2.9, 3.8);
  await page
    .getByRole("textbox", { name: "Waypoint name", exact: true })
    .fill("Second");
  await page.getByRole("button", { name: "Add waypoint" }).click();
  await nav(page, "Missions").click();
  await expect(
    page.getByRole("textbox", { name: "Waypoint 1 name", exact: true }),
  ).toHaveValue("First");
  await page.getByRole("button", { name: "Run route" }).click();
  await expect.poll(() => operations[3]?.type).toBe("route");
  const poses = operations[3].poses as { x: number; y: number }[];
  expect(poses[0].x).toBeCloseTo(-2.5, 1);
  expect(poses[1].y).toBeCloseTo(3.8, 1);
  await nav(page, "Settings").click();
  const speed = page.getByRole("combobox", { name: "Nav2 linear speed" });
  await speed.selectOption("0.045");
  await page.getByRole("combobox", { name: "Nav2 rotation speed" }).selectOption("0.2");
  await page.getByRole("button", { name: "Apply speeds" }).click();
  await expect.poll(() => operations[4]?.linear).toBe(0.045);
  expect(operations[4]?.angular).toBe(0.2);
  await expect(page.getByText("Confirmed 0.045 m/s · 0.20 rad/s")).toBeVisible();
  await expect(speed.locator("option")).toHaveCount(3);
  fixture.pause(false);
  await nav(page, "Navigation").click();
  const resume = page.getByRole("button", { name: "Resume mission" });
  await expect(resume).toBeDisabled();
  fixture.pause(true);
  await resume.click();
  await expect.poll(() => operations[5]?.type).toBe("resume");
  await page.getByRole("button", { name: "Cancel mission" }).click();
  await page.getByRole("button", { name: "Request STOP" }).click();
  await expect
    .poll(() => operations.slice(-2).map((value) => value.type))
    .toEqual(["cancel", "stop"]);
  fixture.disconnect();
  await expect(page.getByText(/ROS 2 stream disconnected/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Request STOP" }),
  ).toBeDisabled();
  expect(fixture.simulationRequests).toHaveLength(0);
});

test("rotated map round trip, cardinal headings and retained goal during replacement", async ({ page }) => {
  const fixture = await mockRobot(page, { web: true });
  await page.goto("/navigation");
  const destination = page.getByRole("button", { name: "Destination", exact: true });
  const heading = page.getByRole("button", { name: "Heading", exact: true });
  for (const [dx, dy, yaw] of [
    [.3, 0, 0], [0, .3, Math.PI / 2], [0, -.3, -Math.PI / 2], [-.3, 0, Math.PI],
  ]) {
    await destination.click();
    await clickMap(page, -2.5, 3.5);
    await heading.click();
    await clickMap(page, -2.5 + dx, 3.5 + dy);
    const button = page.getByRole("button", { name: "Start navigation" });
    const index = fixture.operations.length;
    await button.click();
    await expect.poll(() => fixture.operations.length).toBe(index + 1);
    const pose = fixture.operations[index].pose as { x: number; y: number; yaw: number };
    expect(pose.x).toBeCloseTo(-2.5, 2);
    expect(pose.y).toBeCloseTo(3.5, 2);
    expect(Math.cos(pose.yaw)).toBeCloseTo(Math.cos(yaw), 1);
    expect(Math.sin(pose.yaw)).toBeCloseTo(Math.sin(yaw), 1);
  }
  fixture.acceptGoal({ x: -2.8, y: 3.8, yaw: Math.PI / 2 });
  fixture.pause(true);
  const marker = page.getByTestId("active-goal");
  await expect(marker).toHaveAttribute("transform", "translate(-2.8 -3.8) rotate(-90)");
  await destination.click();
  await clickMap(page, -2.05, 3.05); // Occupied cell at the rotated map origin.
  await expect(marker).toHaveAttribute("transform", "translate(-2.8 -3.8) rotate(-90)");
  await clickMap(page, -3, 4);
  const beforeReplacement = fixture.operations.length;
  await page.getByRole("button", { name: "Replace goal" }).click();
  await expect.poll(() => fixture.operations.length).toBe(beforeReplacement + 1);
  expect(fixture.operations.at(-1)?.type).toBe("navigate");
  const replacement = fixture.operations.at(-1)?.pose as { x: number; y: number; yaw: number };
  expect(replacement.x).toBeCloseTo(-3, 2);
  expect(replacement.y).toBeCloseTo(4, 2);
  fixture.acceptGoal(replacement);
  await expect(marker).toHaveAttribute("transform", new RegExp(`translate\\(${replacement.x} ${-replacement.y}\\)`));
  fixture.acceptGoal(null);
  await expect(marker).toHaveCount(0);
});

test("mobile real monitoring uses all seven pages, live telemetry and the shared theme", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const fixture = await mockRobot(page);
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Mission overview" }),
  ).toBeVisible();
  await expect(page.getByText("1,042", { exact: false })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Left motor response" }),
  ).toBeVisible();
  await nav(page, "Manual Control").click();
  await expect(page.getByRole("button", { name: "Forward" })).toBeDisabled();
  await nav(page, "Navigation").click();
  await expect(
    page.getByRole("button", { name: "Start navigation" }),
  ).toBeDisabled();
  await nav(page, "Missions").click();
  await expect(page.getByRole("heading", { name: "Saved Home" })).toBeVisible();
  await nav(page, "Sensors").click();
  await expect(page.getByTestId("lidar-polar")).toBeVisible();
  await expect(
    page.getByText("0.115 m, 0.020 m", { exact: false }),
  ).toBeVisible();
  for (const label of ["Camera", "IMU", "Battery"]) {
    await expect(
      page
        .locator("dt")
        .filter({ hasText: new RegExp(`^${label}$`) })
        .locator("xpath=following-sibling::dd"),
    ).toHaveText("Unavailable");
  }
  await nav(page, "Diagnostics").click();
  await expect(page.getByText("Requested RPM", { exact: true })).toHaveCount(2);
  await expect(page.getByText("Linked", { exact: true })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export telemetry CSV" }).click();
  expect((await download).suggestedFilename()).toBe("pbl4-ros2.csv");
  await nav(page, "Settings").click();
  await expect(
    page.getByRole("combobox", { name: "Nav2 linear speed" }),
  ).toBeDisabled();
  const theme = page.getByRole("group", { name: "Settings theme" });
  for (const name of ["Light", "Dark", "System"]) {
    await theme.getByRole("radio", { name: `${name} theme` }).check();
    await expect(
      theme.getByRole("radio", { name: `${name} theme` }),
    ).toBeChecked();
  }
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  expect(fixture.operations).toHaveLength(0);
  expect(fixture.simulationRequests).toHaveLength(0);
});

test("Mapping shows hold-to-drive and releases the keyboard command on blur", async ({
  page,
}) => {
  const fixture = await mockRobot(page, { mapping: true });
  await page.goto("/navigation");
  await expect(page.getByRole("button", { name: "Forward" })).toBeEnabled();
  await page.keyboard.down("w");
  await expect
    .poll(() => fixture.operations.some((command) => command.phase === "hold"))
    .toBeTruthy();
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await expect.poll(() => fixture.operations.at(-1)?.phase).toBe("stop");
  await page.keyboard.up("w");
  const button = page.getByRole("button", { name: "Rotate right" });
  const position = await button.boundingBox();
  if (!position) throw Error("Manual button unavailable");
  await page.mouse.move(
    position.x + position.width / 2,
    position.y + position.height / 2,
  );
  await page.mouse.down();
  await expect.poll(() => fixture.operations.at(-1)?.direction).toBe("right");
  await page.mouse.up();
  await expect.poll(() => fixture.operations.at(-1)?.phase).toBe("stop");
});

test("Home stays with the active map identifier", async ({ page }) => {
  const fixture = await mockRobot(page, { web: true });
  await page.goto("/navigation");
  await page.getByRole("button", { name: "Destination", exact: true }).click();
  await clickMap(page, -2.5, 3.4);
  await page.getByRole("button", { name: "Set Selected as Home" }).click();
  await expect(page.getByTestId("home-marker")).toBeVisible();
  fixture.selectMap("amr_classroom_defense", "classroom-fixture");
  await expect(page.getByTestId("home-marker")).toHaveCount(0);
  fixture.selectMap("amr_home_trial_01", "home-fixture");
  await expect(page.getByTestId("home-marker")).toBeVisible();
});


test("recovery keeps the previous path and styles operator confirmation in both themes", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const fixture = await mockRobot(page, { web: true });
  fixture.acceptGoal({ x: -2.8, y: 3.8, yaw: Math.PI / 2 });
  fixture.pause(false, true);
  await page.goto("/navigation");
  await expect(page.getByTestId("navigation-status")).toHaveText("Recovering – mission retained");
  await expect(page.getByRole("button", { name: "Resume mission" })).toHaveCount(0);
  await expect(page.getByTestId("active-goal")).toBeVisible();
  await expect(page.getByTestId("live-plans")).toHaveClass("stale-navigation-path");
  await expect(page.getByText("Previous path · inactive")).toBeVisible();

  fixture.pause(true);
  await expect(page.getByTestId("navigation-status")).toHaveText("Paused – operator confirmation required");
  const resume = page.getByRole("button", { name: "Resume mission" });
  const cancel = page.getByRole("button", { name: "Cancel mission" });
  const stop = page.getByRole("button", { name: "Request STOP" });
  await expect(resume).toBeEnabled();
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await expect(page.locator("html")).toHaveAttribute("data-theme", scheme);
    const heights = await Promise.all([resume, cancel, stop].map(async (button) => (await button.boundingBox())?.height));
    expect(heights).toEqual([44, 44, 44]);
    const screenshots = process.env.PBL4_ACCEPTANCE_SCREENSHOTS;
    if (screenshots) {
      mkdirSync(screenshots, { recursive: true });
      await resume.locator("xpath=ancestor::section[1]").screenshot({
        path: join(screenshots, `resume-cancel-${scheme}.png`),
        animations: "disabled",
      });
    }
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(resume).toBeVisible();
  await expect(cancel).toBeVisible();
  await expect(stop).toBeVisible();
});
