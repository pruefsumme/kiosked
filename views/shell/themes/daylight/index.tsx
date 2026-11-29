/**
 * Daylight: a flat screen whose colour follows the time of day, with big
 * Red Hat Display digits. The built-in kiosked theme.
 */
import { Show } from "solid-js";
import { Text, View } from "@pocketjs/framework/components";
import type { ClockProps, Phase, Theme } from "../api.ts";

/** Each digit sits centred in a fixed cell so proportional figures don't shift the time. */
const CELL = 190;
const DIGIT_H = 300;
/** The baker caps glyph cells at 255 px, so digits bake at 200 px and scale to the 330 px design size. */
const SCALE = 1.65;

function Digit(props: { ch: string; color: string }) {
  return (
    <View class="w-[190] h-[300] items-center justify-center">
      <Text class="text-[200px] font-daylight" style={{ textColor: props.color, scale: SCALE }}>
        {props.ch}
      </Text>
    </View>
  );
}

function DaylightClock(props: ClockProps) {
  const fg = () => props.palette.fg;
  const tailX = 52 + CELL * 4 + 50 + 8;
  return (
    <>
      <View class="absolute left-[52] top-[60] flex-row items-center">
        <Digit ch={props.hours[0]} color={fg()} />
        <Digit ch={props.hours[1]} color={fg()} />
        <View class="w-[50] flex-col items-center gap-[44]">
          <View class="w-[18] h-[18] rounded-full" style={{ bgColor: fg() }} />
          <View class="w-[18] h-[18] rounded-full" style={{ bgColor: fg() }} />
        </View>
        <Digit ch={props.minutes[0]} color={fg()} />
        <Digit ch={props.minutes[1]} color={fg()} />
      </View>

      <Show when={props.meridiem}>
        <Text class="absolute text-[22px] font-bold" style={{ insetL: tailX, insetT: 96, textColor: props.palette.sec }}>
          {props.meridiem}
        </Text>
      </Show>
      <Show when={props.seconds}>
        <Text class="absolute text-[30px]" style={{ insetL: tailX, insetT: 60 + DIGIT_H - 80, textColor: props.palette.sec }}>
          {props.seconds}
        </Text>
      </Show>

      <Text class="absolute left-[64] top-[408] text-[30px]" style={{ textColor: props.palette.sec }}>
        {props.date}
      </Text>
    </>
  );
}

const PHASES: Phase[] = [
  { from: 6, bg: "#BFD7E4", fg: "#0D2B40", sec: "#3A5A6E", track: "#8FB3C6", dim: 0.8 }, // morning
  { from: 10, bg: "#1F4FD8", fg: "#FFFFFF", sec: "#C9D6FF", track: "#3A63D9" }, // day
  { from: 17, bg: "#2C1F3D", fg: "#F3B79B", sec: "#A68DBA", track: "#4E3B66", dim: 0.5 }, // evening
  { from: 22, bg: "#000000", fg: "#9A7144", sec: "#7E5E3C", track: "#2E2216", dim: 0.2 }, // night
];

const theme: Theme = { id: "daylight", name: "Daylight", phases: PHASES, fixed: PHASES[1], Clock: DaylightClock };
export default theme;
