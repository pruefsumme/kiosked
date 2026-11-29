import { defineHostConfig } from "@pocketjs/framework/host-config";

export default defineHostConfig({
  hosts: ["../../devices/alcatel-i213/pocket.host.json"],
  app: {
    id: "dev.kiosked.demo",
    title: "Kiosked Panel Demo",
    version: "0.1.0",
    entry: "main.tsx",
    output: "kiosked-demo",
    framework: "solid",
    viewport: { fixed: { logical: [540, 960], presentation: "native" } },
    features: ["text.glyphs.baked", "input.touch"],
  },
});
