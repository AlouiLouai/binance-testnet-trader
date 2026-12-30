export default function manifest() {
  return {
    name: "Testnet trades",
    short_name: "Trades",
    start_url: "/",
    display: "standalone",
    background_color: "#101317",
    theme_color: "#101317",
    icons: [
      { src: "/icon", sizes: "512x512", type: "image/png" },
      { src: "/apple-icon", sizes: "180x180", type: "image/png" },
    ],
  };
}
