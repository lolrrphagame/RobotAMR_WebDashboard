import type { ThemePreference } from "../theme/ThemeProvider";
import type { Goal } from "../types";

export type Places = { home: Goal | null; route: Goal[] };

export function storedGoal(value: unknown): value is Goal {
  if (!value || typeof value !== "object") return false;
  const goal = value as Goal;
  return (
    [goal.x, goal.y, goal.yaw].every(Number.isFinite) &&
    (goal.name === undefined || typeof goal.name === "string")
  );
}

export function placesPrefix(username: string | null) {
  return `pbl4-ros-places:${username}`;
}

function placesValue(value: unknown): Places {
  const places = value as Places | null;
  if (
    !places ||
    (places.home !== null && !storedGoal(places.home)) ||
    !Array.isArray(places.route) ||
    places.route.length > 32 ||
    !places.route.every(storedGoal)
  )
    throw Error("Invalid Home or waypoint data in the backup.");
  return { home: places.home, route: places.route };
}

// Empty mapId is the pre-map-ID browser entry. The ROS hook only uses it
// when the active map is explicitly identified as the original Home map.
const mapId = /^(?:[0-9a-f]{64})?$/;
const keyFor = (prefix: string, id: string) => (id ? `${prefix}:${id}` : prefix);

export function exportPlaces(username: string, theme: ThemePreference) {
  const prefix = placesPrefix(username);
  const maps = [];
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i);
    if (key !== prefix && !key?.startsWith(`${prefix}:`)) continue;
    const id = key === prefix ? "" : key.slice(prefix.length + 1);
    if (!mapId.test(id)) continue;
    const stored = localStorage.getItem(key);
    if (stored !== null) maps.push({ mapId: id, places: placesValue(JSON.parse(stored)) });
  }
  return JSON.stringify({ version: 1, username, theme, maps }, null, 2);
}

export function importPlaces(username: string, contents: string) {
  const data = JSON.parse(contents);
  if (
    data?.version !== 1 ||
    data.username !== username ||
    !["light", "dark", "system"].includes(data.theme) ||
    !Array.isArray(data.maps)
  )
    throw Error("Choose a PBL4 backup exported by the current account.");

  const prefix = placesPrefix(username);
  const staged = new Map<string, string>();
  for (const record of data.maps) {
    if (typeof record?.mapId !== "string" || !mapId.test(record.mapId))
      throw Error("Invalid map identity in the backup.");
    const key = keyFor(prefix, record.mapId);
    if (staged.has(key)) throw Error("The backup lists the same map twice.");
    staged.set(key, JSON.stringify(placesValue(record.places)));
  }

  const imported: string[] = [];
  let retained = 0;
  try {
    for (const [key, value] of staged) {
      if (localStorage.getItem(key) !== null) {
        retained++;
        continue;
      }
      localStorage.setItem(key, value);
      imported.push(key);
    }
  } catch (error) {
    for (const key of imported) localStorage.removeItem(key);
    throw error;
  }
  return { imported: imported.length, retained, theme: data.theme as ThemePreference };
}
