import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { AppShell } from "@/components/shell/AppShell";

export const metadata: Metadata = {
  title: "Chargeability Monitor · Iberia",
  description: "Chargeability de Iberia: cifras reconciliadas, alertas por excepción con su causa y calidad de los datos.",
};

/**
 * El área de chargeability dentro del hub. El armazón empieza AQUÍ y no en la raíz: el hub no tiene ni secciones ni
 * corte que elegir, y cuando entre la segunda área traerá los suyos sin pelearse con estos.
 */
export default function ChargeabilityLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={null}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
