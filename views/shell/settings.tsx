/**
 * Settings: a section list on the left, the section on the right.
 * Clock and Display change `Settings`; Wi-Fi and About talk to kioskd.
 */
import { createEffect, createSignal, For, type JSX, onCleanup, onMount, Show } from "solid-js";
import { Text, View, type NodeMirror } from "@pocketjs/framework/components";
import { jump } from "@pocketjs/framework/animation";
import { after } from "@pocketjs/framework/clock";
import { createGesture } from "@pocketjs/framework/gesture";
import type { Palette, Theme } from "./themes/api.ts";
import { Keyboard } from "./keyboard.tsx";
import { hasDevice, type Network, readJson, request, type Settings, type Status } from "./system.ts";

// shortcut: glyphs are baked from string literals in the source, so this pulls
// printable ASCII in for network names; non-ASCII names show gaps. Upgrade
// when the runtime can rasterise glyphs on demand.
export const ASCII = " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~";

const CONTENT_X = 316;
const CONTENT_R = 904;
const BAR_W = 400;
const BAR_X = CONTENT_R - BAR_W;
const MIN_BRIGHT = 25;
const MAX_NETWORKS = 5;

type Section = "Clock" | "Display" | "Wi-Fi" | "About";
const SECTIONS: Section[] = ["Clock", "Display", "Wi-Fi", "About"];

/** Named options side by side; the chosen one is filled with the text colour. */
function Choice(props: { options: string[]; index: number; pick: (i: number) => void; p: Palette }) {
  return (
    <View class="flex-row rounded-[6] overflow-hidden">
      <For each={props.options}>
        {(label, i) => (
          <View
            focusable
            onPress={() => props.pick(i())}
            class="w-[150] h-[52] items-center justify-center"
            style={{ bgColor: props.index === i() ? props.p.fg : props.p.track }}
          >
            <Text class="text-[18px] font-bold" style={{ textColor: props.index === i() ? props.p.bg : props.p.fg }}>
              {label}
            </Text>
          </View>
        )}
      </For>
    </View>
  );
}

function Button(props: { label: string; p: Palette; strong?: boolean; onPress: () => void }) {
  return (
    <View
      focusable
      onPress={props.onPress}
      class="h-[48] px-[20] rounded-[6] items-center justify-center active:opacity-60"
      style={{ bgColor: props.strong ? props.p.fg : props.p.track }}
    >
      <Text class="text-[18px] font-bold" style={{ textColor: props.strong ? props.p.bg : props.p.fg }}>{props.label}</Text>
    </View>
  );
}

/** Direct-manipulation brightness: the finger owns the value. */
function BrightnessBar(props: { value: number; onChange: (v: number) => void; p: Palette }) {
  let barEl: NodeMirror | undefined;
  let fillEl: NodeMirror | undefined;
  const set = (x: number) =>
    props.onChange(Math.max(MIN_BRIGHT, Math.min(100, Math.round(((x - BAR_X) / BAR_W) * 100))));

  createEffect(() => {
    if (fillEl) jump(fillEl, "width", Math.round((props.value / 100) * BAR_W));
  });
  onMount(() => {
    createGesture({
      region: { node: () => barEl },
      axis: "x",
      panSlop: 2,
      onDown: (c) => set(c.x),
      onPanMove: (c) => set(c.x),
      onTap: (c) => set(c.x),
    });
  });

  return (
    <View ref={barEl} class="relative h-[52] rounded-[4] overflow-hidden" style={{ width: BAR_W, bgColor: props.p.track }}>
      <View ref={fillEl} class="absolute left-0 top-0 h-[52]" style={{ width: 0, bgColor: props.p.fg }} />
      {/* the label sits at the right end: over the fill only near 100 % */}
      <Text class="absolute right-[16] top-[13] text-[18px] font-bold" style={{ textColor: props.value > 85 ? props.p.bg : props.p.fg }}>
        {`${props.value} %`}
      </Text>
    </View>
  );
}

function Row(props: { label: string; hint?: string; p: Palette; first?: boolean; children?: JSX.Element; onPress?: () => void }) {
  return (
    <>
      <Show when={!props.first}>
        <View class="h-[1]" style={{ bgColor: props.p.track }} />
      </Show>
      <View class="h-[63] flex-row items-center justify-between" focusable={!!props.onPress} onPress={props.onPress}>
        <View class="flex-col gap-[2]">
          <Text class="text-[22px]" style={{ textColor: props.p.fg }}>{props.label}</Text>
          <Show when={props.hint}>
            <Text class="text-[15px]" style={{ textColor: props.p.sec }}>{props.hint}</Text>
          </Show>
        </View>
        {props.children}
      </View>
    </>
  );
}

/** Four bars, filled by signal strength (dBm). */
function SignalBars(props: { dbm: number; p: Palette }) {
  const level = () => (props.dbm >= -55 ? 4 : props.dbm >= -65 ? 3 : props.dbm >= -75 ? 2 : 1);
  return (
    <View class="flex-row items-end gap-[3] h-[20]">
      <For each={[1, 2, 3, 4]}>
        {(n) => <View class="w-[5] rounded-[1]" style={{ height: 5 * n, bgColor: n <= level() ? props.p.fg : props.p.track }} />}
      </For>
    </View>
  );
}

function wifiLine(s: Status | null): string {
  if (!s) return hasDevice ? "Waiting for the system…" : "Not available in this preview";
  switch (s.wifi.state) {
    case "COMPLETED":
      return `Connected to ${s.wifi.ssid}`;
    case "SCANNING":
    case "AUTHENTICATING":
    case "ASSOCIATING":
    case "ASSOCIATED":
    case "4WAY_HANDSHAKE":
    case "GROUP_HANDSHAKE":
      return "Connecting…";
    default:
      return "Not connected";
  }
}

function duration(seconds: number): string {
  const d = Math.floor(seconds / 86400), h = Math.floor((seconds % 86400) / 3600), m = Math.floor((seconds % 3600) / 60);
  return d > 0 ? `${d} d ${h} h` : h > 0 ? `${h} h ${m} min` : `${m} min`;
}

export function SettingsScreen(props: {
  active: boolean;
  settings: Settings;
  update: (patch: Partial<Settings>) => void;
  themes: Theme[];
  theme: Theme;
  p: Palette;
  onDone: () => void;
}) {
  const [section, setSection] = createSignal<Section>("Clock");
  const [status, setStatus] = createSignal<Status | null>(readJson<Status>("status.json"));
  const [networks, setNetworks] = createSignal<Network[]>([]);
  const [scanning, setScanning] = createSignal(false);
  const [askFor, setAskFor] = createSignal<string | null>(null); // SSID awaiting a password

  // Poll kioskd's files while Settings is on screen; it rewrites status every 3 s.
  let lastStatus = "", lastNets = "";
  const poll = () => {
    if (!props.active) return;
    const s = readJson<Status>("status.json");
    const sText = JSON.stringify(s);
    if (sText !== lastStatus) (lastStatus = sText), setStatus(s);
    if (section() === "Wi-Fi") {
      const n = readJson<Network[]>("networks.json") ?? [];
      const nText = JSON.stringify(n);
      if (nText !== lastNets) {
        lastNets = nText;
        setScanning(false);
        setNetworks(n.sort((a, b) => b.signal - a.signal).slice(0, MAX_NETWORKS));
      }
    }
  };
  onMount(() => {
    let alive = true;
    const loop = () => {
      if (!alive) return;
      poll();
      after(1, loop);
    };
    loop();
    onCleanup(() => (alive = false));
  });

  const scan = () => {
    if (!hasDevice) return;
    setScanning(true);
    request("scan");
    after(10, () => setScanning(false));
  };
  createEffect(() => {
    if (props.active && section() === "Wi-Fi") scan();
  });

  const join = (n: Network) => {
    if (n.saved) request("select", n.ssid);
    else if (!n.secure) request("connect", n.ssid, "");
    else setAskFor(n.ssid);
  };

  const clockRows = () => [
    { label: "Theme", hint: "Clock face and colours", options: props.themes.map((t) => t.name),
      index: props.themes.indexOf(props.theme), pick: (i: number) => props.update({ theme: props.themes[i].id }) },
    { label: "Clock", hint: "How hours are counted", options: ["24-hour", "12-hour"],
      index: props.settings.use24h ? 0 : 1, pick: (i: number) => props.update({ use24h: i === 0 }) },
    { label: "Seconds", hint: "Uses a little more battery", options: ["Off", "On"],
      index: props.settings.seconds ? 1 : 0, pick: (i: number) => props.update({ seconds: i === 1 }) },
  ];

  return (
    <View class="absolute inset-0" style={{ bgColor: props.p.bg }}>
      {/* header */}
      <View class="absolute left-[56] right-[56] top-[24] h-[64] flex-row items-center justify-between">
        <Text class="text-[34px] font-bold" style={{ textColor: props.p.fg }}>Settings</Text>
        <Button label="Done" p={props.p} strong onPress={props.onDone} />
      </View>

      {/* section list */}
      <View class="absolute left-[40] top-[112] w-[236] flex-col gap-[4]">
        <For each={SECTIONS}>
          {(name) => (
            <View
              focusable
              onPress={() => setSection(name)}
              class="h-[56] px-[16] rounded-[6] flex-row items-center"
              style={{ bgColor: section() === name ? props.p.track : props.p.bg }}
            >
              <Text class="text-[22px]" style={{ textColor: props.p.fg }}>{name}</Text>
            </View>
          )}
        </For>
      </View>

      {/* section content */}
      <View class="absolute top-[112] flex-col" style={{ insetL: CONTENT_X, width: CONTENT_R - CONTENT_X }}>
        <Show when={section() === "Clock"}>
          <For each={clockRows()}>
            {(r, i) => (
              <Row label={r.label} hint={r.hint} p={props.p} first={i() === 0}>
                <Choice options={r.options} index={r.index} pick={r.pick} p={props.p} />
              </Row>
            )}
          </For>
        </Show>

        <Show when={section() === "Display"}>
          <Row label="Brightness" p={props.p} first>
            <BrightnessBar value={props.settings.brightness} onChange={(v) => props.update({ brightness: v })} p={props.p} />
          </Row>
          <Show when={props.theme.phases.length > 1}>
            <Row label="Colour by time of day" hint="Dark and dimmer at night" p={props.p}>
              <Choice options={["On", "Off"]} index={props.settings.tint ? 0 : 1} pick={(i) => props.update({ tint: i === 0 })} p={props.p} />
            </Row>
          </Show>
        </Show>

        <Show when={section() === "Wi-Fi"}>
          <Row label={wifiLine(status())} hint={status()?.ip || undefined} p={props.p} first>
            <Button label={scanning() ? "Scanning…" : "Scan"} p={props.p} onPress={scan} />
          </Row>
          <For each={networks()}>
            {(n) => (
              <Row
                label={n.ssid}
                hint={[n.saved ? "Saved" : "", n.secure ? "Secured" : "Open"].filter(Boolean).join(" · ")}
                p={props.p}
                onPress={() => join(n)}
              >
                <View class="flex-row items-center gap-[16]">
                  <Show when={n.saved}>
                    <Button label="Forget" p={props.p} onPress={() => request("forget", n.ssid)} />
                  </Show>
                  <SignalBars dbm={n.signal} p={props.p} />
                </View>
              </Row>
            )}
          </For>
        </Show>

        <Show when={section() === "About"}>
          <For
            each={[
              ["Battery", status() ? `${status()!.battery.level} %${status()!.battery.charging ? ", charging" : ""}` : "–"],
              ["IP address", status()?.ip || "–"],
              ["Wi-Fi address", status()?.mac || "–"],
              ["Running for", status() ? duration(status()!.uptime) : "–"],
              ["Free storage", status()?.free || "–"],
            ]}
          >
            {([label, value], i) => (
              <Row label={label} p={props.p} first={i() === 0}>
                <Text class="text-[22px]" style={{ textColor: props.p.sec }}>{value}</Text>
              </Row>
            )}
          </For>
        </Show>
      </View>

      <Show when={askFor()}>
        <Keyboard
          title={`Password for ${askFor()}`}
          action="Connect"
          p={props.p}
          onCancel={() => setAskFor(null)}
          onDone={(pass) => {
            request("connect", askFor()!, pass);
            setAskFor(null);
          }}
        />
      </Show>
    </View>
  );
}
