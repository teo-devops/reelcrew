import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Studio · Producción",
  description: "Plataforma de producción de studio-agents: campañas, aprobaciones, jobs, biblioteca y sistema",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
