import type { ReactNode } from "react";
import { ScrollX } from "./ScrollX";

/**
 * Minimal GFM subset for Consulta answers: paragraphs, #-headings, bullet lists, pipe tables, **bold**, *italic*, `code`.
 * Everything is rendered as React text nodes: raw HTML in the answer is shown as text, never injected.
 */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={i} className="rounded-sm bg-sunken px-1">{part.slice(1, -1)}</code>;
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>;
    return part;
  });
}

const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const isSeparator = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
const BULLET = /^\s*[-*]\s+/;
const HEADING = /^(#{1,3})\s+(.*)$/;

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const at = (k: number) => lines[k] ?? "";
  const out: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = at(i);
    if (!line.trim()) {
      i++;
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      out.push(<p key={i} className="mt-4 font-semibold text-ink">{inline(heading[2] ?? "")}</p>);
      i++;
      continue;
    }
    if (BULLET.test(line)) {
      const items: string[] = [];
      while (i < lines.length && BULLET.test(at(i))) items.push(at(i++).replace(BULLET, ""));
      out.push(
        <ul key={i} className="list-disc space-y-1 pl-5">
          {items.map((it, k) => <li key={k}>{inline(it)}</li>)}
        </ul>,
      );
      continue;
    }
    if (line.trim().startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && at(i).trim().startsWith("|")) {
        if (!isSeparator(at(i))) rows.push(cells(at(i)));
        i++;
      }
      const head = rows[0] ?? [];
      const body = rows.slice(1);
      out.push(
        <ScrollX key={i}>
          <table className="min-w-full text-body">
            <thead>
              <tr>{head.map((c, k) => <th key={k} scope="col" className="border-b border-hairline px-2 py-1 text-left font-medium text-muted">{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {body.map((r, k) => (
                <tr key={k}>{r.map((c, j) => <td key={j} className="border-b border-hairline px-2 py-1">{inline(c)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </ScrollX>,
      );
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && at(i).trim() && !HEADING.test(at(i)) && !BULLET.test(at(i)) && !at(i).trim().startsWith("|")) para.push(at(i++));
    out.push(<p key={i}>{inline(para.join(" "))}</p>);
  }
  return <div className="space-y-2 text-body text-ink">{out}</div>;
}
