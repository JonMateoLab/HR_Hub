import Link from "next/link";
import { AREA } from "@/lib/cut";

export default function NotFound() {
  return (
    <div className="rounded-2xl border border-dashed border-border bg-surface px-6 py-8">
      <p className="text-body font-semibold text-ink">Página no encontrada</p>
      <p className="mt-1 text-body text-muted">
        Esa dirección no existe.{" "}
        <Link href={AREA} className="font-medium text-accent underline underline-offset-4">
          Volver al resumen
        </Link>
      </p>
    </div>
  );
}
