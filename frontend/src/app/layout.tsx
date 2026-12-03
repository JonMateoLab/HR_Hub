import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/geist";
import "./globals.css";

export const metadata: Metadata = {
  title: "HR Hub · Iberia",
  description: "Las cifras de RR. HH. de Iberia en un sitio: cada área con su motor, sus datos y su evidencia.",
};

/**
 * La raíz es el hub, no un portal: aquí no hay lateral, ni periodo, ni corte, porque esas tres cosas son de un área
 * concreta. Cada área monta su propio armazón en su `layout` (el de chargeability, en `chargeability/layout.tsx`).
 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
