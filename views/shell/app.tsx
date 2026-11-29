/**
 * Kiosked shell — clock, app grid, settings.
 *
 * Three surfaces share one 960×540 canvas. The clock is home; a tap opens
 * the app grid, and an app opens as a full screen over it. The clock face
 * and colours come from the selected theme (themes/). Surfaces switch
 * instantly; the only motion is the clock face's own. Settings persist and
 * the backlight is set through kioskd (system.ts).
 */
import { createEffect, createSignal, onCleanup, onMount, Show } from "solid-js";
import { Text, View, type NodeMirror } from "@pocketjs/framework/components";
import { jump } from "@pocketjs/framework/animation";
import { after } from "@pocketjs/framework/clock";
import { phaseAt, type Palette } from "./themes/api.ts";
import { THEMES } from "./themes/index.ts";
import { SettingsScreen } from "./settings.tsx";
import { hasDevice, loadSettings, type Settings, write } from "./system.ts";

const SCREEN_H = 540;

const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

type Surface = "home" | "apps" | "settings";

function pad2(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

/** Two sliders, drawn from primitives — no icon font, no bitmaps. */
function SlidersIcon(props: { color: string; knob: string }) {
  return (
    <View class="relative w-[34] h-[34]">
      <View class="absolute left-[4] top-[9] w-[26] h-[3] rounded-full" style={{ bgColor: props.color }} />
      <View class="absolute left-[18] top-[4] w-[13] h-[13] rounded-full border-[3]" style={{ bgColor: props.knob, borderColor: props.color }} />
      <View class="absolute left-[4] top-[23] w-[26] h-[3] rounded-full" style={{ bgColor: props.color }} />
      <View class="absolute left-[8] top-[18] w-[13] h-[13] rounded-full border-[3]" style={{ bgColor: props.knob, borderColor: props.color }} />
    </View>
  );
}

function AppTile(props: { label: string; p: Palette; onOpen: () => void; children: any }) {
  return (
    <View focusable onPress={props.onOpen} class="w-[96] flex-col items-center gap-[8]">
      <View class="w-[68] h-[68] rounded-[20] items-center justify-center" style={{ bgColor: props.p.track }}>
        {props.children}
      </View>
      <Text class="text-[15px]" style={{ textColor: props.p.fg }}>{props.label}</Text>
    </View>
  );
}

export default function KioskedShell() {
  const [surface, setSurface] = createSignal<Surface>("home");
  const [now, setNow] = createSignal(new Date());
  const [settings, setSettings] = createSignal<Settings>(loadSettings());
  const update = (patch: Partial<Settings>) => setSettings({ ...settings(), ...patch });

  let gridEl: NodeMirror | undefined;
  let settingsEl: NodeMirror | undefined;

  const theme = () => THEMES.find((t) => t.id === settings().theme) ?? THEMES[0];
  const phase = () => phaseAt(now().getHours(), theme().phases);
  const palette = (): Palette => (settings().tint ? phase() : theme().fixed);

  const hours = () => {
    const h = now().getHours();
    return settings().use24h ? pad2(h) : `${h % 12 || 12}`.padStart(2, " ");
  };
  const dateLine = () => `${WEEKDAYS[now().getDay()]}, ${now().getDate()} ${MONTHS[now().getMonth()]}`;

  // Backlight in percent: the user's level, lowered by the phase at night.
  const backlight = () => Math.round(settings().brightness * (settings().tint ? phase().dim ?? 1 : 1));

  createEffect(() => write("settings.json", JSON.stringify(settings())));
  createEffect(() => write("brightness", `${backlight()}`));

  onMount(() => {
    let alive = true;
    const tick = () => {
      if (!alive) return;
      const d = new Date();
      // Without seconds on screen, one repaint per minute is enough.
      if (settings().seconds || d.getMinutes() !== now().getMinutes()) setNow(d);
      after(1, tick);
    };
    after(1, tick);
    onCleanup(() => {
      alive = false;
    });
  });

  createEffect(() => {
    const s = surface();
    if (!gridEl || !settingsEl) return;
    // No transitions: the software renderer manages ~10–30 fps on a full-screen tween.
    jump(gridEl, "translateY", s === "apps" ? 0 : SCREEN_H);
    jump(settingsEl, "translateY", s === "settings" ? 0 : SCREEN_H);
  });

  return (
    <View class="relative w-full h-full bg-[#000000] overflow-hidden">
      <View class="absolute inset-0" style={{ bgColor: palette().bg }}>
        {/* ── clock ─────────────────────────────────────────────────── */}
        <View class="absolute inset-0" focusable onPress={() => setSurface("apps")}>
          {(() => {
            const Clock = theme().Clock;
            return (
              <Clock
                hours={hours()}
                minutes={pad2(now().getMinutes())}
                seconds={settings().seconds ? pad2(now().getSeconds()) : undefined}
                meridiem={settings().use24h ? undefined : now().getHours() >= 12 ? "PM" : "AM"}
                date={dateLine()}
                palette={palette()}
              />
            );
          })()}
        </View>

        {/* ── app grid: tap empty space to go back to the clock ───────── */}
        <View
          ref={gridEl}
          class="absolute inset-0 flex-row flex-wrap items-start gap-[28] px-[56] pt-[48]"
          focusable
          onPress={() => setSurface("home")}
          style={{ translateY: SCREEN_H, bgColor: palette().bg }}
        >
          <AppTile label="Settings" p={palette()} onOpen={() => setSurface("settings")}>
            <SlidersIcon color={palette().fg} knob={palette().track} />
          </AppTile>
        </View>

        {/* ── settings ──────────────────────────────────────────────── */}
        <View ref={settingsEl} class="absolute inset-0" style={{ translateY: SCREEN_H }}>
          <SettingsScreen
            active={surface() === "settings"}
            settings={settings()}
            update={update}
            themes={THEMES}
            theme={theme()}
            p={palette()}
            onDone={() => setSurface("home")}
          />
        </View>
      </View>

      {/* Without kioskd (a desktop preview) there is no backlight: dim with a veil that lets touches through. */}
      <Show when={!hasDevice}>
        <View class="absolute inset-0 bg-[#000000]" style={{ opacity: 0.7 * (1 - backlight() / 100), hitPass: 1 }} />
      </Show>
    </View>
  );
}
