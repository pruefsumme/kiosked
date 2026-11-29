/**
 * Full-screen text entry for Wi-Fi passwords: a field and a three-layer
 * keyboard (letters, numbers, symbols). Shift capitalises the next letter.
 */
import { createSignal, For, Show } from "solid-js";
import { Text, View } from "@pocketjs/framework/components";
import type { Palette } from "./themes/api.ts";

const LAYERS: Record<string, string[]> = {
  abc: ["qwertyuiop", "asdfghjkl", "zxcvbnm"],
  "123": ["1234567890", "@#$%&*-+=/", "!?_'\":;"],
  "#+=": ["~`|\\<>[]{}", ".,^()"],
};
const NEXT_LAYER: Record<string, string> = { abc: "123", "123": "#+=", "#+=": "abc" };
const MAX_LEN = 63; // WPA passphrase limit
const MIN_LEN = 8;

function Key(props: { label: string; w: number; p: Palette; strong?: boolean; onPress: () => void }) {
  return (
    <View
      focusable
      onPress={props.onPress}
      class="h-[72] rounded-[8] items-center justify-center active:opacity-60"
      style={{ width: props.w, bgColor: props.strong ? props.p.fg : props.p.track }}
    >
      <Text
        class={props.label.length > 1 ? "text-[18px] font-bold" : "text-[22px]"}
        style={{ textColor: props.strong ? props.p.bg : props.p.fg }}
      >
        {props.label}
      </Text>
    </View>
  );
}

export function Keyboard(props: {
  title: string;
  action: string;
  p: Palette;
  onDone: (text: string) => void;
  onCancel: () => void;
}) {
  const [text, setText] = createSignal("");
  const [layer, setLayer] = createSignal("abc");
  const [shift, setShift] = createSignal(false);
  const [reveal, setReveal] = createSignal(false);

  const type = (ch: string) => {
    if (text().length >= MAX_LEN) return;
    setText(text() + (shift() ? ch.toUpperCase() : ch));
    setShift(false);
  };
  const ready = () => text().length >= MIN_LEN;

  return (
    <View class="absolute inset-0 flex-col px-[16] pt-[16] gap-[8]" style={{ bgColor: props.p.bg }}>
      <View class="h-[56] flex-row items-center justify-between px-[8]">
        <Text class="text-[22px]" style={{ textColor: props.p.fg }}>{props.title}</Text>
        <View class="flex-row gap-[8]">
          <Key label={reveal() ? "Hide" : "Show"} w={100} p={props.p} onPress={() => setReveal(!reveal())} />
          <Key label="Cancel" w={120} p={props.p} onPress={props.onCancel} />
        </View>
      </View>

      <View class="h-[64] rounded-[8] flex-row items-center px-[20]" style={{ bgColor: props.p.track }}>
        <Text class="text-[30px]" style={{ textColor: props.p.fg }}>
          {reveal() ? text() : "•".repeat(text().length)}
        </Text>
        <Show when={text().length > 0 && !ready()}>
          <Text class="text-[15px] ml-[16]" style={{ textColor: props.p.sec }}>At least 8 characters</Text>
        </Show>
      </View>

      <View class="flex-col items-center gap-[8] mt-[8]">
        <For each={LAYERS[layer()]}>
          {(row, i) => (
            <View class="flex-row gap-[8]">
              <Show when={i() === 2}>
                <Show
                  when={layer() === "abc"}
                  fallback={<Key label={NEXT_LAYER[layer()]} w={130} p={props.p} onPress={() => setLayer(NEXT_LAYER[layer()])} />}
                >
                  <Key label="Shift" w={130} p={props.p} strong={shift()} onPress={() => setShift(!shift())} />
                </Show>
              </Show>
              <For each={[...row]}>
                {(ch) => <Key label={shift() ? ch.toUpperCase() : ch} w={86} p={props.p} onPress={() => type(ch)} />}
              </For>
              <Show when={i() === 2}>
                <Key label="Delete" w={130} p={props.p} onPress={() => setText(text().slice(0, -1))} />
              </Show>
            </View>
          )}
        </For>
        <View class="flex-row gap-[8]">
          <Key label={layer() === "abc" ? "123" : "abc"} w={130} p={props.p} onPress={() => setLayer(layer() === "abc" ? "123" : "abc")} />
          <Key label="space" w={480} p={props.p} onPress={() => type(" ")} />
          <Key label={props.action} w={226} p={props.p} strong={ready()} onPress={() => ready() && props.onDone(text())} />
        </View>
      </View>
    </View>
  );
}
