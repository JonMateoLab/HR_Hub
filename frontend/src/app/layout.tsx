import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import "@fontsource-variable/geist";
import "./globals.css";
import { AppShell } from "@/components/shell/AppShell";

export const metadata: Metadata = {
  title: "Chargeability Monitor · Iberia",
  description: "Chargeability de Iberia: cifras reconciliadas, alertas por excepción con su causa y calidad de los datos.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es">
      <body>
        <Suspense fallback={null}>
          <AppShell>{children}</AppShell>
        </Suspense>
      </body>
    </html>
  );
}
