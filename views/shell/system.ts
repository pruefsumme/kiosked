/**
 * The device side of the shell: settings that survive a restart, device
 * status and Wi-Fi. All of it goes through the runtime's `kiosked` bridge
 * (files in $KIOSKED_DATA) to runtime/kioskd.sh. Where the runtime has no
 * bridge (a desktop preview), reads return null and writes are dropped.
 */
interface Bridge {
  read(name: string): string | null;
  write(name: string, text: string): boolean;
}
const bridge = (globalThis as { kiosked?: Bridge }).kiosked;

export const hasDevice = bridge !== undefined;

export function readJson<T>(name: string): T | null {
  const text = bridge?.read(name);
  if (!text) return null;
  try {
    return JSON.parse(text) as T;
  } catch {
    return null; // a file kioskd is still writing is never torn, but a hand-edited one can be
  }
}

export function write(name: string, text: string): void {
  bridge?.write(name, text);
}

export interface Settings {
  theme: string;
  use24h: boolean;
  seconds: boolean;
  tint: boolean;
  brightness: number; // 25-100
}

export const DEFAULT_SETTINGS: Settings = { theme: "daylight", use24h: true, seconds: false, tint: true, brightness: 100 };

export function loadSettings(): Settings {
  return { ...DEFAULT_SETTINGS, ...readJson<Partial<Settings>>("settings.json") };
}

export interface Status {
  wifi: { state: string; ssid: string; signal: number };
  ip: string;
  mac: string;
  battery: { level: number; charging: boolean };
  uptime: number;
  free: string;
}

export interface Network {
  ssid: string;
  signal: number;
  secure: boolean;
  saved: boolean;
}

/** One request at a time; kioskd removes the file once it has acted on it. */
export function request(...lines: string[]): void {
  write("request", lines.join("\n") + "\n");
}
