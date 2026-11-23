import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Studio · Revisión",
  description: "Campañas, aprobaciones y agentes en vivo de studio-agents",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
