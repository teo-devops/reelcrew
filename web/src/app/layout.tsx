import type { Metadata } from "next";
import "./globals.css";
import { THEME_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: "Studio · Producción",
  description: "Plataforma de producción de studio-agents: campañas, aprobaciones, jobs, biblioteca y sistema",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: THEME_SCRIPT pone data-theme antes de que React hidrate
    // data-theme="dark" de partida: el tema por defecto, también sin JS o sin almacenamiento
    <html lang="es" data-theme="dark" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
