import { ImageResponse } from "next/og";

// Three rising bars.
export function icon(px) {
  const bar = (h) => <div style={{ width: px * 0.14, height: px * h, background: "#14181d", borderRadius: px * 0.03 }} />;
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", alignItems: "flex-end", justifyContent: "center", gap: px * 0.07, paddingBottom: px * 0.24, background: "#f0b90b" }}>
        {bar(0.2)}
        {bar(0.34)}
        {bar(0.52)}
      </div>
    ),
    { width: px, height: px },
  );
}
