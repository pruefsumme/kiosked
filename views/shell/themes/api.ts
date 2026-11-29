/**
 * Theme contract. A theme is a folder in views/shell/themes/<id>/ with:
 *
 *   index.tsx  default-exports a `Theme`
 *   fonts.ts   default-exports a `ThemeFonts` (plain data, read by the build)
 *
 * To install one, put its folder there (or `git clone` its repo into it) and
 * rebuild. `kiosked` generates themes/index.ts and themes/fonts.ts from the
 * folders present; Daylight comes first and is the default.
 */
import type { Component } from "solid-js";

/** Colours the shell uses for its own screens (app grid, settings). */
export interface Palette {
  bg: string;    // screen
  fg: string;    // digits, primary text
  sec: string;   // date, hints
  track: string; // tiles, dividers, unselected options, empty bar
}

export interface Phase extends Palette {
  from: number; // first hour of the phase (0–23)
  /** Backlight factor (0–1] while "Colour by time of day" is on; default 1. */
  dim?: number;
}

export interface ClockProps {
  hours: string; // two characters; a leading space hides the tens digit
  minutes: string;
  seconds?: string;
  meridiem?: string;
  date: string;
  palette: Palette;
}

export interface Theme {
  id: string;
  name: string; // shown in Settings
  /** One or more palettes by hour, ascending `from`. One entry = fixed colours. */
  phases: Phase[];
  /** Palette when "Colour by time of day" is off. */
  fixed: Palette;
  Clock: Component<ClockProps>;
}

/** Font files are relative to the theme folder. Face names must be unique
 *  across themes (lower-case letters/digits), so prefix them with the theme id. */
export interface ThemeFonts {
  faces: Record<string, string>;
  sizes: { px: number; face: string; lineHeight?: number }[];
}

/** The phase whose window contains `hour`; before the first start wraps to the last. */
export function phaseAt(hour: number, phases: Phase[]): Phase {
  let hit = phases[phases.length - 1];
  for (const p of phases) if (hour >= p.from) hit = p;
  return hit;
}
