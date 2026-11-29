import { createSignal, onCleanup, onMount, Show } from "solid-js";
import { Text, View, type NodeMirror } from "@pocketjs/framework/components";
import { animate, spring } from "@pocketjs/framework/animation";
import { after } from "@pocketjs/framework/clock";

interface Tile {
  id: string;
  label: string;
  sub: string;
  bar: string;
}

const TILES: Tile[] = [
  {
    id: "lights",
    label: "Studio Lights",
    sub: "Warm 2700K · Tap to toggle",
    bar: "h-1 w-full rounded-sm bg-gradient-to-r from-amber-400 to-orange-500",
  },
  {
    id: "climate",
    label: "Room Climate",
    sub: "21.5 C · Eco Mode",
    bar: "h-1 w-full rounded-sm bg-gradient-to-r from-cyan-400 to-blue-500",
  },
  {
    id: "focus",
    label: "Focus Panel",
    sub: "Do Not Disturb",
    bar: "h-1 w-full rounded-sm bg-gradient-to-r from-emerald-400 to-teal-500",
  },
];

function Banner(props: { text: string }) {
  let el: NodeMirror | undefined;

  onMount(() => {
    if (el) spring(el, "translateY", 0);
  });

  return (
    <View
      ref={el}
      style={{ translateY: 28 }}
      class="flex-row items-center gap-3 p-4 rounded-xl bg-slate-800 border-slate-700 shadow-md"
    >
      <View class="w-2 h-8 rounded-full bg-blue-400" />
      <View class="flex-col gap-1">
        <Text class="text-xs text-blue-400 font-bold">LAST INTERACTION</Text>
        <Text class="text-base text-white font-bold">{props.text}</Text>
      </View>
    </View>
  );
}

export default function KioskedDemo() {
  const [ticks, setTicks] = createSignal(0);
  const [taps, setTaps] = createSignal(0);
  const [active, setActive] = createSignal<Record<string, boolean>>({
    lights: true,
    climate: false,
    focus: false,
  });
  const [banner, setBanner] = createSignal("Tap any card to test touch + springs");

  let glowA: NodeMirror | undefined;
  let glowB: NodeMirror | undefined;

  onMount(() => {
    // Ambient background motion handled natively in Rust (zero steady-state JS).
    if (glowA) animate(glowA, "translateX", 240, { dur: 12000, easing: "linear" });
    if (glowB) animate(glowB, "translateX", -220, { dur: 15000, easing: "linear" });

    let alive = true;
    const step = () => {
      if (!alive) return;
      setTicks((t) => t + 1);
      after(1, step);
    };
    after(1, step);
    onCleanup(() => {
      alive = false;
    });
  });

  const toggle = (tile: Tile) => {
    const next = !active()[tile.id];
    setActive({ ...active(), [tile.id]: next });
    setTaps((n) => n + 1);
    setBanner(`${tile.label}: ${next ? "ON" : "OFF"} (tap #${taps()})`);
  };

  const mm = () => String(Math.floor(ticks() / 60) % 60).padStart(2, "0");
  const ss = () => String(ticks() % 60).padStart(2, "0");

  return (
    <View class="relative flex-col w-full h-full p-6 gap-5 bg-slate-950 overflow-hidden">
      <View
        ref={glowA}
        class="absolute left-0 top-[140] w-72 h-2 rounded-full opacity-50 bg-gradient-to-r from-blue-500 to-transparent"
        style={{ translateX: -40 }}
      />
      <View
        ref={glowB}
        class="absolute left-[220] top-[760] w-64 h-2 rounded-full opacity-40 bg-gradient-to-l from-emerald-400 to-transparent"
        style={{ translateX: 0 }}
      />

      <View class="flex-row items-center justify-between pt-2">
        <View class="flex-col gap-1">
          <Text class="text-xs text-blue-400 tracking-wide font-bold">KIOSKED · POCKETJS</Text>
          <Text class="text-2xl text-white font-bold">Alcatel Pixi 7</Text>
        </View>
        <View class="px-3 py-1 rounded-xl bg-slate-800 border-slate-700">
          <Text class="text-xs text-emerald-400 font-bold">60 FPS SW</Text>
        </View>
      </View>

      <View class="flex-col items-center justify-center py-8 px-6 rounded-xl bg-slate-900 border-slate-800 shadow-md gap-2">
        <Text class="text-xs text-slate-400 tracking-wide">SESSION TIMER</Text>
        <Text class="text-4xl text-white font-bold">{`${mm()}:${ss()}`}</Text>
        <Text class="text-xs text-slate-400">{`Taps registered: ${taps()}`}</Text>
      </View>

      <View class="flex-col gap-3">
        {TILES.map((tile) => (
          <View
            focusable
            onPress={() => toggle(tile)}
            class={
              active()[tile.id]
                ? "flex-col gap-2 p-4 rounded-xl bg-slate-800 border-blue-500 shadow-md"
                : "flex-col gap-2 p-4 rounded-xl bg-slate-900 border-slate-800 shadow-md"
            }
          >
            <View class={tile.bar} />
            <View class="flex-row items-center justify-between pt-1">
              <View class="flex-col gap-1">
                <Text class="text-lg text-white font-bold">{tile.label}</Text>
                <Text class="text-xs text-slate-400">{tile.sub}</Text>
              </View>
              <View
                class={
                  active()[tile.id]
                    ? "px-3 py-1 rounded-xl bg-blue-600"
                    : "px-3 py-1 rounded-xl bg-slate-800"
                }
              >
                <Text class="text-xs text-white font-bold">
                  {active()[tile.id] ? "ON" : "OFF"}
                </Text>
              </View>
            </View>
          </View>
        ))}
      </View>

      <View class="grow flex-col justify-end pb-2">
        <Show when={banner()} keyed>
          {(msg) => <Banner text={msg} />}
        </Show>
      </View>
    </View>
  );
}
