import { createEffect, createSignal, onCleanup, onMount, Show } from "solid-js";
import { Text, View, type NodeMirror } from "@pocketjs/framework/components";
import { animate, jump, spring } from "@pocketjs/framework/animation";
import { after } from "@pocketjs/framework/clock";
import { createGesture } from "@pocketjs/framework/gesture";

type TabId = "clock" | "studio" | "focus";
type ThemeMode = "night" | "day";
type SceneId = "work" | "focus" | "lounge" | "standby";
type ClimateMode = "ECO" | "HEAT" | "COOL";

interface SceneDef {
  id: SceneId;
  idx: string;
  label: string;
  meta: string;
  dimmer: number;
  keyLight: number;
  ambient: number;
}

const SCENES: SceneDef[] = [
  { id: "work", idx: "01", label: "WORK", meta: "4000K · 82%", dimmer: 82, keyLight: 85, ambient: 45 },
  { id: "focus", idx: "02", label: "FOCUS", meta: "DND · 56%", dimmer: 56, keyLight: 60, ambient: 20 },
  { id: "lounge", idx: "03", label: "LOUNGE", meta: "2400K · 28%", dimmer: 28, keyLight: 25, ambient: 70 },
  { id: "standby", idx: "04", label: "STANDBY", meta: "ALL OFF", dimmer: 0, keyLight: 0, ambient: 0 },
];

const DAYS_SHORT = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
const DAYS_FULL = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS_SHORT = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const MONTHS_FULL = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const FOCUS_PRESETS = [
  { label: "15M", seconds: 15 * 60 },
  { label: "25M", seconds: 25 * 60 },
  { label: "45M", seconds: 45 * 60 },
  { label: "05M", seconds: 5 * 60 },
];

function pad2(n: number): string {
  return n < 10 ? `0${n}` : `${n}`;
}

/**
 * Tactile horizontal hardware fader (direct-manipulation touch scrub + tap spring).
 * Uses jump() during active drag for zero-latency tracking and spring() on tap.
 */
function HardwareFader(props: {
  code: string;
  label: string;
  unit?: string;
  value: () => number;
  onChange: (v: number) => void;
  trackWidth: number;
  trackLeft: number;
  trackTop: number;
  day: () => boolean;
}) {
  let trackEl: NodeMirror | undefined;
  let fillEl: NodeMirror | undefined;
  let capEl: NodeMirror | undefined;
  const CAP_W = 24;

  const usableW = () => Math.max(1, props.trackWidth - CAP_W);

  const applyVisual = (pct: number, immediate: boolean) => {
    const clamped = Math.max(0, Math.min(100, Math.round(pct)));
    const capX = Math.round((clamped / 100) * usableW());
    const fillW = Math.max(4, capX + Math.round(CAP_W / 2));
    if (immediate) {
      if (fillEl) jump(fillEl, "width", fillW);
      if (capEl) jump(capEl, "translateX", capX);
    } else {
      if (fillEl) spring(fillEl, "width", fillW);
      if (capEl) spring(capEl, "translateX", capX);
    }
  };

  createEffect(() => {
    applyVisual(props.value(), false);
  });

  const valueFromX = (x: number): number => {
    const rel = (x - props.trackLeft - CAP_W / 2) / usableW();
    return Math.max(0, Math.min(100, Math.round(rel * 100)));
  };

  onMount(() => {
    applyVisual(props.value(), true);
    createGesture({
      region: {
        node: () => trackEl,
        rect: () => ({ x: props.trackLeft - 8, y: props.trackTop - 10, w: props.trackWidth + 16, h: 64 }),
      },
      axis: "x",
      panSlop: 3,
      onDown(c) {
        const next = valueFromX(c.x);
        props.onChange(next);
        applyVisual(next, true);
      },
      onPanMove(c) {
        const next = valueFromX(c.x);
        props.onChange(next);
        applyVisual(next, true);
      },
      onTap(c) {
        const next = valueFromX(c.x);
        props.onChange(next);
        applyVisual(next, false);
      },
    });
  });

  return (
    <View class="flex-col gap-2 w-full">
      <View class="flex-row items-center justify-between w-full">
        <View class="flex-row items-center gap-2">
          <Text class={props.day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
            {props.code}
          </Text>
          <Text class={props.day() ? "text-xs font-bold tracking-wide text-[#181817]" : "text-xs font-bold tracking-wide text-[#E8E5DE]"}>
            {props.label}
          </Text>
        </View>
        <Text class={props.day() ? "text-sm font-mono text-[#181817]" : "text-sm font-mono text-[#F2EFE9]"}>
          {`${props.value()}${props.unit ?? "%"}`}
        </Text>
      </View>

      {/* Fader channel */}
      <View
        ref={trackEl}
        class={
          props.day()
            ? "relative h-[44] w-full rounded bg-[#DFDDD6] border border-[#C8C5BC] justify-center"
            : "relative h-[44] w-full rounded bg-[#141413] border border-[#2A2A27] justify-center"
        }
      >
        {/* Recessed center slot */}
        <View
          class={
            props.day()
              ? "absolute left-0 top-[19] h-[6] w-full bg-[#CECBC3]"
              : "absolute left-0 top-[19] h-[6] w-full bg-[#1E1E1C]"
          }
        />
        {/* Active signal fill */}
        <View
          ref={fillEl}
          class="absolute left-0 top-[19] h-[6] bg-[#FF4D1A]"
          style={{ width: 4 }}
        />
        {/* Physical fader cap */}
        <View
          ref={capEl}
          class={
            props.day()
              ? "absolute left-0 top-[5] w-[24] h-[32] rounded-sm bg-[#F7F5F0] border border-[#ABA89E] items-center justify-center"
              : "absolute left-0 top-[5] w-[24] h-[32] rounded-sm bg-[#2D2D2A] border border-[#4A4A45] items-center justify-center"
          }
          style={{ translateX: 0 }}
        >
          <View class="w-[2] h-[16] bg-[#FF4D1A]" />
        </View>
      </View>

      {/* Ruler calibration ticks */}
      <View class="flex-row items-center justify-between w-full px-1">
        <Text class={props.day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#575651]"}>0</Text>
        <Text class={props.day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#575651]"}>25</Text>
        <Text class={props.day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#575651]"}>50</Text>
        <Text class={props.day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#575651]"}>75</Text>
        <Text class={props.day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#575651]"}>100</Text>
      </View>
    </View>
  );
}

/**
 * Physical rocker switch with spring-animated actuator thumb.
 */
function RockerSwitch(props: {
  code: string;
  label: string;
  sub: string;
  on: () => boolean;
  onToggle: () => void;
  day: () => boolean;
}) {
  let thumbEl: NodeMirror | undefined;

  createEffect(() => {
    if (thumbEl) {
      spring(thumbEl, "translateX", props.on() ? 22 : 0);
    }
  });

  onMount(() => {
    if (thumbEl) {
      jump(thumbEl, "translateX", props.on() ? 22 : 0);
    }
  });

  return (
    <View
      focusable
      onPress={props.onToggle}
      class={
        props.day()
          ? props.on()
            ? "w-[219] h-full flex-row items-center justify-between px-4 py-3 rounded bg-[#F5F3ED] border border-[#C6C3B9]"
            : "w-[219] h-full flex-row items-center justify-between px-4 py-3 rounded bg-[#E6E4DD] border border-[#D4D1C8]"
          : props.on()
            ? "w-[219] h-full flex-row items-center justify-between px-4 py-3 rounded bg-[#1E1E1C] border border-[#363632]"
            : "w-[219] h-full flex-row items-center justify-between px-4 py-3 rounded bg-[#151514] border border-[#242422]"
      }
    >
      <View class="flex-col gap-1">
        <View class="flex-row items-center gap-2">
          <View
            class={
              props.on()
                ? "w-[6] h-[6] rounded-full bg-[#FF4D1A]"
                : props.day()
                  ? "w-[6] h-[6] rounded-full bg-[#C4C1B8]"
                  : "w-[6] h-[6] rounded-full bg-[#32322F]"
            }
          />
          <Text class={props.day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
            {props.code}
          </Text>
        </View>
        <Text class={props.day() ? "text-sm font-bold text-[#181817]" : "text-sm font-bold text-[#F2EFE9]"}>
          {props.label}
        </Text>
        <Text class={props.day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
          {props.sub}
        </Text>
      </View>

      {/* Mechanical toggle track */}
      <View
        class={
          props.on()
            ? "relative w-[48] h-[26] rounded-sm bg-[#FF4D1A] border border-[#E04314]"
            : props.day()
              ? "relative w-[48] h-[26] rounded-sm bg-[#D1CEC6] border border-[#BDBAB0]"
              : "relative w-[48] h-[26] rounded-sm bg-[#111110] border border-[#2E2E2B]"
        }
      >
        <View
          ref={thumbEl}
          class={
            props.day()
              ? "absolute left-[3] top-[3] w-[18] h-[18] rounded-sm bg-[#FAF8F4]"
              : "absolute left-[3] top-[3] w-[18] h-[18] rounded-sm bg-[#ECE9E2]"
          }
          style={{ translateX: props.on() ? 22 : 0 }}
        />
      </View>
    </View>
  );
}

/**
 * Animated tab container: crisp 160ms ease-out slide-in on mount.
 */
function PanelStage(props: { children: any }) {
  let el: NodeMirror | undefined;
  onMount(() => {
    if (el) {
      animate(el, "translateY", 0, { dur: 160, easing: "out" });
      animate(el, "opacity", 1, { dur: 160, easing: "out" });
    }
  });
  return (
    <View
      ref={el}
      class="grow flex-row w-full h-full"
      style={{ translateY: 10, opacity: 0 }}
    >
      {props.children}
    </View>
  );
}

export default function KioskedPanel() {
  const [tab, setTab] = createSignal<TabId>("clock");
  const [theme, setTheme] = createSignal<ThemeMode>("night");
  const [use24h, setUse24h] = createSignal(true);
  const [now, setNow] = createSignal(new Date());

  // Studio controls state
  const [scene, setScene] = createSignal<SceneId>("work");
  const [dimmer, setDimmer] = createSignal(82);
  const [keyLight, setKeyLight] = createSignal(85);
  const [ambient, setAmbient] = createSignal(45);
  const [gain, setGain] = createSignal(64);
  const [temp, setTemp] = createSignal(21.5);
  const [climateMode, setClimateMode] = createSignal<ClimateMode>("ECO");
  const [switches, setSwitches] = createSignal<Record<string, boolean>>({
    desk: true,
    monitor: true,
    purifier: false,
    dnd: false,
  });

  // Focus timer state
  const [focusTotal, setFocusTotal] = createSignal(25 * 60);
  const [focusLeft, setFocusLeft] = createSignal(25 * 60);
  const [focusRunning, setFocusRunning] = createSignal(false);

  const day = () => theme() === "day";

  let navPillEl: NodeMirror | undefined;
  let secBarEl: NodeMirror | undefined;

  const TAB_INDEX: Record<TabId, number> = { clock: 0, studio: 1, focus: 2 };
  const TAB_W = 104;

  createEffect(() => {
    const idx = TAB_INDEX[tab()];
    if (navPillEl) {
      spring(navPillEl, "translateX", idx * TAB_W);
    }
  });

  onMount(() => {
    if (navPillEl) jump(navPillEl, "translateX", 0);

    let alive = true;
    const tick = () => {
      if (!alive) return;
      const d = new Date();
      setNow(d);
      if (focusRunning()) {
        setFocusLeft((rem) => {
          if (rem <= 1) {
            setFocusRunning(false);
            return 0;
          }
          return rem - 1;
        });
      }
      after(1, tick);
    };
    after(1, tick);
    onCleanup(() => {
      alive = false;
    });
  });

  // Animate the 60-second precision progress sweep smoothly when on Clock tab
  createEffect(() => {
    const s = now().getSeconds();
    if (tab() === "clock" && secBarEl) {
      const targetW = Math.max(4, Math.round(((s + 1) / 60) * 512));
      if (s === 0) {
        jump(secBarEl, "width", targetW);
      } else {
        animate(secBarEl, "width", targetW, { dur: 220, easing: "out" });
      }
    }
  });

  const selectScene = (s: SceneDef) => {
    setScene(s.id);
    setDimmer(s.dimmer);
    setKeyLight(s.keyLight);
    setAmbient(s.ambient);
    setSwitches((prev) => ({
      ...prev,
      dnd: s.id === "focus",
      desk: s.id !== "standby",
    }));
  };

  const toggleSwitch = (key: string) => {
    setSwitches((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const adjustTemp = (delta: number) => {
    setTemp((t) => Math.max(16, Math.min(28, Math.round((t + delta) * 2) / 2)));
  };

  const cycleClimate = () => {
    setClimateMode((m) => (m === "ECO" ? "HEAT" : m === "HEAT" ? "COOL" : "ECO"));
  };

  const selectPreset = (seconds: number) => {
    setFocusRunning(false);
    setFocusTotal(seconds);
    setFocusLeft(seconds);
  };

  // Formatted time & date
  const hoursStr = () => {
    const h = now().getHours();
    if (use24h()) return pad2(h);
    const h12 = h % 12 || 12;
    return pad2(h12);
  };
  const minsStr = () => pad2(now().getMinutes());
  const secsStr = () => pad2(now().getSeconds());
  const ampmStr = () => (now().getHours() >= 12 ? "PM" : "AM");
  const colonVisible = () => now().getSeconds() % 2 === 0;
  const dateShort = () => {
    const d = now();
    return `${DAYS_SHORT[d.getDay()]} ${pad2(d.getDate())} ${MONTHS_SHORT[d.getMonth()]}`;
  };
  const dateLong = () => {
    const d = now();
    return `${DAYS_FULL[d.getDay()]}, ${d.getDate()} ${MONTHS_FULL[d.getMonth()]} ${d.getFullYear()}`;
  };
  const activeSceneObj = () => SCENES.find((s) => s.id === scene()) ?? SCENES[0];

  const focusMinStr = () => pad2(Math.floor(focusLeft() / 60));
  const focusSecStr = () => pad2(focusLeft() % 60);
  const focusProgressW = () => {
    const total = Math.max(1, focusTotal());
    const done = total - focusLeft();
    return Math.max(4, Math.round((done / total) * 512));
  };

  return (
    <View
      class={
        day()
          ? "flex-col w-full h-full bg-[#ECEAE4] overflow-hidden"
          : "flex-col w-full h-full bg-[#111110] overflow-hidden"
      }
    >
      {/* ── TOP INSTRUMENT STRIP (48px) ───────────────────────────────── */}
      <View class="flex-row items-center justify-between h-[48] px-6 w-full shrink-0">
        {/* Left hardware identity */}
        <View class="flex-row items-center gap-3 w-[240]">
          <View class="w-[8] h-[8] rounded-full bg-[#FF4D1A]" />
          <Text class={day() ? "text-xs font-mono tracking-wide text-[#181817]" : "text-xs font-mono tracking-wide text-[#F2EFE9]"}>
            KIOSKED
          </Text>
          <View class={day() ? "w-[1] h-[12] bg-[#C8C5BC]" : "w-[1] h-[12] bg-[#2C2C29]"} />
          <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
            PANEL 01
          </Text>
        </View>

        {/* Center 3-mode segmented hardware rail with spring pill */}
        <View
          class={
            day()
              ? "relative flex-row items-center w-[316] h-[32] p-[2] rounded bg-[#DFDDD6] border border-[#C8C5BC]"
              : "relative flex-row items-center w-[316] h-[32] p-[2] rounded bg-[#181817] border border-[#2A2A27]"
          }
        >
          <View
            ref={navPillEl}
            class={
              day()
                ? "absolute left-[2] top-[2] w-[104] h-[26] rounded-sm bg-[#FAF8F4] border border-[#C6C3B9]"
                : "absolute left-[2] top-[2] w-[104] h-[26] rounded-sm bg-[#282825] border border-[#3C3C37]"
            }
            style={{ translateX: 0 }}
          />
          {(
            [
              { id: "clock", label: "01 CLOCK" },
              { id: "studio", label: "02 STUDIO" },
              { id: "focus", label: "03 FOCUS" },
            ] as const
          ).map((item) => (
            <View
              focusable
              onPress={() => setTab(item.id)}
              class="w-[104] h-[26] items-center justify-center"
            >
              <Text
                class={
                  tab() === item.id
                    ? day()
                      ? "text-[11px] font-mono text-[#181817]"
                      : "text-[11px] font-mono text-[#F2EFE9]"
                    : day()
                      ? "text-[11px] font-mono text-[#7A776F]"
                      : "text-[11px] font-mono text-[#6E6C66]"
                }
              >
                {item.label}
              </Text>
            </View>
          ))}
        </View>

        {/* Right telemetry + Day/Night chassis toggle */}
        <View class="flex-row items-center justify-end gap-3 w-[240]">
          <Text class={day() ? "text-[11px] font-mono text-[#6E6B63]" : "text-[11px] font-mono text-[#8F8D86]"}>
            {dateShort()}
          </Text>
          <View
            focusable
            onPress={() => setTheme((t) => (t === "night" ? "day" : "night"))}
            class={
              day()
                ? "px-2 py-1 rounded-sm bg-[#DFDDD6] border border-[#C2BFB6]"
                : "px-2 py-1 rounded-sm bg-[#1B1B19] border border-[#2E2E2B]"
            }
          >
            <Text class={day() ? "text-[11px] font-mono text-[#181817]" : "text-[11px] font-mono text-[#CFCBC2]"}>
              {day() ? "DAY" : "NIGHT"}
            </Text>
          </View>
        </View>
      </View>

      {/* Top hairline seam */}
      <View class={day() ? "h-[1] w-full bg-[#D0CDC5] shrink-0" : "h-[1] w-full bg-[#242422] shrink-0"} />

      {/* ── MAIN VIEWPORT (491px) ─────────────────────────────────────── */}
      <View class="grow flex-row w-full overflow-hidden">
        {/* ═══════════════ TAB 01: CLOCK + QUICK SCENES ═══════════════ */}
        <Show when={tab() === "clock"}>
          <PanelStage>
            {/* Left 60% (576px): Monumental Horology Bay */}
            <View class="w-[576] h-full flex-col justify-between p-8">
              {/* Bay header */}
              <View class="flex-row items-center justify-between w-full">
                <View class="flex-row items-center gap-2">
                  <View class="w-[6] h-[6] rounded-full bg-[#34C77B]" />
                  <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                    LOCAL TIME · SYNCED
                  </Text>
                </View>
                <View
                  focusable
                  onPress={() => setUse24h((v) => !v)}
                  class={
                    day()
                      ? "px-2 py-1 rounded-sm bg-[#E2E0D9] border border-[#C8C5BC]"
                      : "px-2 py-1 rounded-sm bg-[#1A1A18] border border-[#2C2C29]"
                  }
                >
                  <Text class={day() ? "text-[11px] font-mono text-[#181817]" : "text-[11px] font-mono text-[#A8A59E]"}>
                    {use24h() ? "24H" : "12H"}
                  </Text>
                </View>
              </View>

              {/* Monumental clock readout */}
              <View class="flex-col gap-6 w-full">
                <View class="flex-row items-end justify-between w-full">
                  <View class="flex-row items-center gap-2">
                    <Text class={day() ? "text-[108px] font-bold text-[#141413]" : "text-[108px] font-bold text-[#F2EFE9]"}>
                      {hoursStr()}
                    </Text>
                    <Text
                      class={
                        colonVisible()
                          ? "text-[108px] font-bold text-[#FF4D1A]"
                          : day()
                            ? "text-[108px] font-bold text-[#D9A798]"
                            : "text-[108px] font-bold text-[#5C2617]"
                      }
                    >
                      :
                    </Text>
                    <Text class={day() ? "text-[108px] font-bold text-[#141413]" : "text-[108px] font-bold text-[#F2EFE9]"}>
                      {minsStr()}
                    </Text>
                  </View>

                  <View class="flex-col items-end gap-1 pb-3">
                    <Show when={!use24h()}>
                      <Text class="text-xs font-mono text-[#FF4D1A]">{ampmStr()}</Text>
                    </Show>
                    <Text class={day() ? "text-[22px] font-mono text-[#6E6B63]" : "text-[22px] font-mono text-[#8F8D86]"}>
                      {`:${secsStr()}`}
                    </Text>
                  </View>
                </View>

                {/* Precision 60-second sweep rail */}
                <View class="flex-col gap-2 w-full">
                  <View
                    class={
                      day()
                        ? "relative w-[512] h-[4] bg-[#D6D3CB] overflow-hidden"
                        : "relative w-[512] h-[4] bg-[#222220] overflow-hidden"
                    }
                  >
                    <View
                      ref={secBarEl}
                      class="absolute left-0 top-0 h-[4] bg-[#FF4D1A]"
                      style={{ width: Math.max(4, Math.round(((now().getSeconds() + 1) / 60) * 512)) }}
                    />
                  </View>
                  <View class="flex-row items-center justify-between w-[512]">
                    <Text class={day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#52514C]"}>00</Text>
                    <Text class={day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#52514C]"}>15</Text>
                    <Text class={day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#52514C]"}>30</Text>
                    <Text class={day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#52514C]"}>45</Text>
                    <Text class={day() ? "text-[11px] font-mono text-[#8A877E]" : "text-[11px] font-mono text-[#52514C]"}>60</Text>
                  </View>
                </View>
              </View>

              {/* Footer date + live status telemetry */}
              <View class="flex-row items-center justify-between w-full">
                <Text class={day() ? "text-base text-[#42413D]" : "text-base text-[#B5B2AA]"}>
                  {dateLong()}
                </Text>
                <View class="flex-row items-center gap-3">
                  <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                    {`SCENE // ${activeSceneObj().label}`}
                  </Text>
                  <Text class={day() ? "text-[11px] font-mono text-[#181817]" : "text-[11px] font-mono text-[#F2EFE9]"}>
                    {`${temp().toFixed(1)}°C`}
                  </Text>
                </View>
              </View>
            </View>

            {/* Vertical hairline seam */}
            <View class={day() ? "w-[1] h-full bg-[#D0CDC5] shrink-0" : "w-[1] h-full bg-[#242422] shrink-0"} />

            {/* Right 40% (383px): Scene Switch Bay + Master Dimmer Fader */}
            <View class="grow h-full flex-col">
              {/* Upper bay: 2x2 Tactile Scene Keys */}
              <View class="flex-col gap-3 p-6 grow">
                <View class="flex-row items-center justify-between w-full">
                  <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                    SCENE SELECTOR
                  </Text>
                  <Text class="text-[11px] font-mono text-[#FF4D1A]">
                    {activeSceneObj().idx}
                  </Text>
                </View>

                <View class="grow flex-col gap-3">
                  {[SCENES.slice(0, 2), SCENES.slice(2, 4)].map((pair) => (
                    <View class="grow flex-row gap-3">
                      {pair.map((s) => (
                        <View
                          focusable
                          onPress={() => selectScene(s)}
                          class={
                            scene() === s.id
                              ? day()
                                ? "w-[161] h-full flex-col justify-between p-4 rounded bg-[#FAF8F4] border border-[#181817]"
                                : "w-[161] h-full flex-col justify-between p-4 rounded bg-[#232321] border border-[#4A4A44]"
                              : day()
                                ? "w-[161] h-full flex-col justify-between p-4 rounded bg-[#E4E2DB] border border-[#CFCBC2]"
                                : "w-[161] h-full flex-col justify-between p-4 rounded bg-[#161615] border border-[#242422]"
                          }
                        >
                          <View class="flex-row items-center justify-between w-full">
                            <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
                              {s.idx}
                            </Text>
                            <View
                              class={
                                scene() === s.id
                                  ? "w-[8] h-[8] rounded-full bg-[#FF4D1A]"
                                  : day()
                                    ? "w-[8] h-[8] rounded-full bg-[#C8C5BC]"
                                    : "w-[8] h-[8] rounded-full bg-[#2B2B28]"
                              }
                            />
                          </View>
                          <View class="flex-col gap-1">
                            <Text
                              class={
                                scene() === s.id
                                  ? day()
                                    ? "text-base font-bold text-[#141413]"
                                    : "text-base font-bold text-[#F2EFE9]"
                                  : day()
                                    ? "text-base font-bold text-[#4D4B46]"
                                    : "text-base font-bold text-[#9A9890]"
                              }
                            >
                              {s.label}
                            </Text>
                            <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#65635E]"}>
                              {s.meta}
                            </Text>
                          </View>
                        </View>
                      ))}
                    </View>
                  ))}
                </View>
              </View>

              {/* Horizontal hairline seam */}
              <View class={day() ? "h-[1] w-full bg-[#D0CDC5] shrink-0" : "h-[1] w-full bg-[#242422] shrink-0"} />

              {/* Lower bay: Direct-manipulation Master Dimmer */}
              <View class="p-6 shrink-0">
                <HardwareFader
                  code="CH-00"
                  label="MASTER DIMMER"
                  value={dimmer}
                  onChange={(v) => setDimmer(v)}
                  trackWidth={335}
                  trackLeft={601}
                  trackTop={415}
                  day={day}
                />
              </View>
            </View>
          </PanelStage>
        </Show>

        {/* ═══════════════ TAB 02: STUDIO CONSOLE ═════════════════════ */}
        <Show when={tab() === "studio"}>
          <PanelStage>
            {/* Left Column (460px): 3 Tactile Fader Channels */}
            <View class="w-[460] h-full flex-col justify-between p-7">
              <View class="flex-row items-center justify-between w-full">
                <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                  ANALOG MIXER · 3CH
                </Text>
                <Text class="text-[11px] font-mono text-[#FF4D1A]">LIVE</Text>
              </View>

              <HardwareFader
                code="CH-01"
                label="KEY LIGHT"
                value={keyLight}
                onChange={setKeyLight}
                trackWidth={404}
                trackLeft={28}
                trackTop={124}
                day={day}
              />

              <HardwareFader
                code="CH-02"
                label="AMBIENT STRIP"
                value={ambient}
                onChange={setAmbient}
                trackWidth={404}
                trackLeft={28}
                trackTop={254}
                day={day}
              />

              <HardwareFader
                code="CH-03"
                label="MONITOR GAIN"
                value={gain}
                onChange={setGain}
                trackWidth={404}
                trackLeft={28}
                trackTop={384}
                day={day}
              />
            </View>

            {/* Vertical hairline seam */}
            <View class={day() ? "w-[1] h-full bg-[#D0CDC5] shrink-0" : "w-[1] h-full bg-[#242422] shrink-0"} />

            {/* Right Column (499px): Climate Instrument + 4 Rocker Switches */}
            <View class="grow h-full flex-col">
              {/* Climate bay */}
              <View class="flex-col gap-4 p-6 shrink-0">
                <View class="flex-row items-center justify-between w-full">
                  <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                    CLIMATE SETPOINT
                  </Text>
                  <View
                    focusable
                    onPress={cycleClimate}
                    class={
                      day()
                        ? "px-3 py-1 rounded-sm bg-[#DFDDD6] border border-[#C6C3B9]"
                        : "px-3 py-1 rounded-sm bg-[#1E1E1C] border border-[#32322F]"
                    }
                  >
                    <Text class="text-[11px] font-mono text-[#FF4D1A]">{`MODE // ${climateMode()}`}</Text>
                  </View>
                </View>

                <View class="flex-row items-center justify-between w-full">
                  <View class="flex-col gap-1">
                    <Text class={day() ? "text-[44px] font-bold text-[#141413]" : "text-[44px] font-bold text-[#F2EFE9]"}>
                      {`${temp().toFixed(1)}°C`}
                    </Text>
                    <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#6E6C66]"}>
                      AMBIENT 20.8°C · HUMIDITY 46%
                    </Text>
                  </View>

                  <View class="flex-row items-center gap-3">
                    <View
                      focusable
                      onPress={() => adjustTemp(-0.5)}
                      class={
                        day()
                          ? "w-[56] h-[56] rounded bg-[#F7F5F0] border border-[#BDBAB0] items-center justify-center"
                          : "w-[56] h-[56] rounded bg-[#1E1E1C] border border-[#343430] items-center justify-center"
                      }
                    >
                      <Text class={day() ? "text-[28px] font-bold text-[#181817]" : "text-[28px] font-bold text-[#F2EFE9]"}>
                        −
                      </Text>
                    </View>
                    <View
                      focusable
                      onPress={() => adjustTemp(0.5)}
                      class={
                        day()
                          ? "w-[56] h-[56] rounded bg-[#F7F5F0] border border-[#BDBAB0] items-center justify-center"
                          : "w-[56] h-[56] rounded bg-[#1E1E1C] border border-[#343430] items-center justify-center"
                      }
                    >
                      <Text class={day() ? "text-[28px] font-bold text-[#181817]" : "text-[28px] font-bold text-[#F2EFE9]"}>
                        +
                      </Text>
                    </View>
                  </View>
                </View>
              </View>

              {/* Horizontal hairline seam */}
              <View class={day() ? "h-[1] w-full bg-[#D0CDC5] shrink-0" : "h-[1] w-full bg-[#242422] shrink-0"} />

              {/* 4 Physical Rocker Switches */}
              <View class="grow flex-col gap-3 p-6">
                <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                  CIRCUIT BREAKERS
                </Text>
                <View class="grow flex-row gap-3">
                  <RockerSwitch
                    code="SW-01"
                    label="DESK LAMP"
                    sub="2700K LED"
                    on={() => switches().desk}
                    onToggle={() => toggleSwitch("desk")}
                    day={day}
                  />
                  <RockerSwitch
                    code="SW-02"
                    label="MONITORS"
                    sub="AUDIO BUS"
                    on={() => switches().monitor}
                    onToggle={() => toggleSwitch("monitor")}
                    day={day}
                  />
                </View>
                <View class="grow flex-row gap-3">
                  <RockerSwitch
                    code="SW-03"
                    label="PURIFIER"
                    sub="HEPA LOW"
                    on={() => switches().purifier}
                    onToggle={() => toggleSwitch("purifier")}
                    day={day}
                  />
                  <RockerSwitch
                    code="SW-04"
                    label="DND SIGN"
                    sub="DOOR LED"
                    on={() => switches().dnd}
                    onToggle={() => toggleSwitch("dnd")}
                    day={day}
                  />
                </View>
              </View>
            </View>
          </PanelStage>
        </Show>

        {/* ═══════════════ TAB 03: FOCUS CHRONOGRAPH ══════════════════ */}
        <Show when={tab() === "focus"}>
          <PanelStage>
            {/* Left 60%: Monumental Countdown */}
            <View class="w-[576] h-full flex-col justify-between p-8">
              <View class="flex-row items-center justify-between w-full">
                <View class="flex-row items-center gap-2">
                  <View
                    class={
                      focusRunning()
                        ? "w-[8] h-[8] rounded-full bg-[#FF4D1A]"
                        : "w-[8] h-[8] rounded-full bg-[#575651]"
                    }
                  />
                  <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                    {focusRunning() ? "INTERVAL ACTIVE" : "CHRONOGRAPH STANDBY"}
                  </Text>
                </View>
                <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                  {`${Math.round(focusTotal() / 60)} MIN BLOCK`}
                </Text>
              </View>

              <View class="flex-col gap-6 w-full">
                <View class="flex-row items-center gap-2">
                  <Text class={day() ? "text-[108px] font-bold text-[#141413]" : "text-[108px] font-bold text-[#F2EFE9]"}>
                    {focusMinStr()}
                  </Text>
                  <Text class="text-[108px] font-bold text-[#FF4D1A]">:</Text>
                  <Text class={day() ? "text-[108px] font-bold text-[#141413]" : "text-[108px] font-bold text-[#F2EFE9]"}>
                    {focusSecStr()}
                  </Text>
                </View>

                {/* Progress track */}
                <View
                  class={
                    day()
                      ? "relative w-[512] h-[6] bg-[#D6D3CB] overflow-hidden"
                      : "relative w-[512] h-[6] bg-[#222220] overflow-hidden"
                  }
                >
                  <View
                    class="absolute left-0 top-0 h-[6] bg-[#FF4D1A]"
                    style={{ width: focusProgressW() }}
                  />
                </View>
              </View>

              <Text class={day() ? "text-xs font-mono text-[#7A776F]" : "text-xs font-mono text-[#6E6C66]"}>
                DEEP WORK SESSION · DISTRACTIONS MUTED
              </Text>
            </View>

            {/* Vertical hairline seam */}
            <View class={day() ? "w-[1] h-full bg-[#D0CDC5] shrink-0" : "w-[1] h-full bg-[#242422] shrink-0"} />

            {/* Right 40%: Presets + Hardware Triggers */}
            <View class="grow h-full flex-col justify-between p-6">
              <View class="flex-col gap-3">
                <Text class={day() ? "text-[11px] font-mono text-[#7A776F]" : "text-[11px] font-mono text-[#787670]"}>
                  DURATION PRESETS
                </Text>
                <View class="flex-row gap-3">
                  {FOCUS_PRESETS.slice(0, 2).map((p) => (
                    <View
                      focusable
                      onPress={() => selectPreset(p.seconds)}
                      class={
                        focusTotal() === p.seconds
                          ? day()
                            ? "w-[161] h-[68] rounded bg-[#FAF8F4] border border-[#181817] items-center justify-center"
                            : "w-[161] h-[68] rounded bg-[#232321] border border-[#4A4A44] items-center justify-center"
                          : day()
                            ? "w-[161] h-[68] rounded bg-[#E4E2DB] border border-[#CFCBC2] items-center justify-center"
                            : "w-[161] h-[68] rounded bg-[#161615] border border-[#242422] items-center justify-center"
                      }
                    >
                      <Text class={day() ? "text-[22px] font-mono text-[#181817]" : "text-[22px] font-mono text-[#F2EFE9]"}>
                        {p.label}
                      </Text>
                    </View>
                  ))}
                </View>
                <View class="flex-row gap-3">
                  {FOCUS_PRESETS.slice(2, 4).map((p) => (
                    <View
                      focusable
                      onPress={() => selectPreset(p.seconds)}
                      class={
                        focusTotal() === p.seconds
                          ? day()
                            ? "w-[161] h-[68] rounded bg-[#FAF8F4] border border-[#181817] items-center justify-center"
                            : "w-[161] h-[68] rounded bg-[#232321] border border-[#4A4A44] items-center justify-center"
                          : day()
                            ? "w-[161] h-[68] rounded bg-[#E4E2DB] border border-[#CFCBC2] items-center justify-center"
                            : "w-[161] h-[68] rounded bg-[#161615] border border-[#242422] items-center justify-center"
                      }
                    >
                      <Text class={day() ? "text-[22px] font-mono text-[#181817]" : "text-[22px] font-mono text-[#F2EFE9]"}>
                        {p.label}
                      </Text>
                    </View>
                  ))}
                </View>
              </View>

              <View class="flex-col gap-3">
                <View
                  focusable
                  onPress={() => {
                    if (focusLeft() === 0) setFocusLeft(focusTotal());
                    setFocusRunning((r) => !r);
                  }}
                  class={
                    focusRunning()
                      ? day()
                        ? "h-[64] w-full rounded bg-[#181817] items-center justify-center"
                        : "h-[64] w-full rounded bg-[#2A2A27] border border-[#4A4A45] items-center justify-center"
                      : "h-[64] w-full rounded bg-[#FF4D1A] items-center justify-center"
                  }
                >
                  <Text class="text-base font-bold tracking-wide text-[#FAF8F4]">
                    {focusRunning() ? "PAUSE" : "START INTERVAL"}
                  </Text>
                </View>

                <View
                  focusable
                  onPress={() => {
                    setFocusRunning(false);
                    setFocusLeft(focusTotal());
                  }}
                  class={
                    day()
                      ? "h-[48] w-full rounded bg-[#E2E0D9] border border-[#C8C5BC] items-center justify-center"
                      : "h-[48] w-full rounded bg-[#181817] border border-[#2A2A27] items-center justify-center"
                  }
                >
                  <Text class={day() ? "text-xs font-mono tracking-wide text-[#42413D]" : "text-xs font-mono tracking-wide text-[#9A9890]"}>
                    RESET
                  </Text>
                </View>
              </View>
            </View>
          </PanelStage>
        </Show>
      </View>
    </View>
  );
}
