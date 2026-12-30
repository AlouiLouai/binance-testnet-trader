import "./globals.css";

export const metadata = { title: "Trades", robots: { index: false }, appleWebApp: { capable: true, title: "Trades" } };
export const viewport = { width: "device-width", initialScale: 1, viewportFit: "cover", colorScheme: "light dark" };

export default function Layout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
