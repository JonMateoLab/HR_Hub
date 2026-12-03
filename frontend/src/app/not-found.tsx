import Link from "next/link";

/** La página que no existe, vista desde el hub: el portal tiene la suya dentro de `chargeability/`. */
export default function NotFound() {
  return (
    <main className="mx-auto w-full max-w-[1180px] px-4 py-16 md:px-6">
      <p className="text-body font-semibold text-ink">Página no encontrada</p>
      <p className="mt-1 text-body text-muted">
        Esa dirección no existe.{" "}
        <Link href="/" className="font-medium text-accent underline underline-offset-4">
          Volver a las áreas
        </Link>
      </p>
    </main>
  );
}
