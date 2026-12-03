"use client";

import { useEffect } from "react";

import { SNAPSHOT, snapshotRoot } from "@/lib/api";
import { installSnapshotLinks } from "@/lib/snapshotnav";

// Los trozos de JavaScript que Next pide sobre la marcha llevan la ruta cosida dentro («/_next/…»), que Tile no
// puede reescribir porque no está en el HTML. Esto le dice a webpack de dónde cogerlos: del prefijo real de la copia.
// eslint-disable-next-line @typescript-eslint/no-unused-vars -- webpack lo sustituye por su propia variable
declare let __webpack_public_path__: string;

/** En la copia congelada, los enlaces son cargas de página enteras y no navegaciones del router (ver `snapshotnav`).
 *  No pinta nada y en el portal vivo no hace nada. */
export default function SnapshotNav() {
  useEffect(() => {
    if (!SNAPSHOT) return;
    __webpack_public_path__ = `${snapshotRoot()}_next/`;
    return installSnapshotLinks();
  }, []);
  return null;
}
