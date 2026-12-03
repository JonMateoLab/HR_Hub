/**
 * Lo que toda hoja de Cargable pregunta de una fila antes de pintarla. Estaba copiado en el Resumen, en Foco, en el perfil
 * por escalafón y en `filters.ts`, cada uno con su propia cadena: una copia es la ocasión de que una pantalla trate una
 * fila distinto a su vecina.
 */

/** La fila que suma a las demás («Total Iberia», «Total Manager»): se pinta en negrita y nunca se filtra por ella. */
export const isTotal = (label: string) => label.startsWith("Total ");

/** «(direct)», «(no data)»: un cajón, no una unidad de la organización, así que no se puede filtrar por él. */
export const isNotANode = (label: string) => label.startsWith("(");

/** Cómo se llama en pantalla cada nivel de Org Unit. */
export const ORG_UNIT_NAME: Record<string, string> = {
  l3: "Org Unit L3",
  l4: "Org Unit L4",
  l5: "Org Unit L5",
  l6: "Org Unit L6",
  l7: "Org Unit L7",
};
