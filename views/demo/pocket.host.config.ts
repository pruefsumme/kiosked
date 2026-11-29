import { defineHostConfig } from "@pocketjs/framework/host-config";

export default defineHostConfig({
  hosts: ["../../devices/alcatel-i213/pocket.host.json"],
  app: {
    id: "dev.kiosked.panel",
    title: "Kiosked Studio Panel",
    version: "0.2.0",
    entry: "main.tsx",
    output: "kiosked-panel",
    framework: "solid",
    viewport: { fixed: { logical: [960, 540], presentation: "native" } },
    features: ["text.glyphs.baked", "input.touch"],
    fonts: {
      slots: [
        { slot: 24, px: 108, face: "bold", lineHeight: 112 },
        { slot: 25, px: 44, face: "bold", lineHeight: 48 },
        { slot: 26, px: 28, face: "bold", lineHeight: 32 },
        { slot: 27, px: 22, face: "mono", lineHeight: 26 },
        { slot: 28, px: 11, face: "mono", lineHeight: 14 },
      ],
    },
  },
});
