import type { ThemeFonts } from "../api.ts";

// The baker caps glyph cells at 255 px, so digits bake at 200 px and the face scales them.
const fonts: ThemeFonts = {
  faces: { daylight: "RedHatDisplay-Bold.ttf" },
  sizes: [{ px: 200, face: "daylight", lineHeight: 240 }],
};
export default fonts;
