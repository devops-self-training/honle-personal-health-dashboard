import type { ReactNode } from "react";

/**
 * Small Markdown renderer for review text: headings, paragraphs, bullet and numbered lists,
 * pipe tables, rules, **bold**, *italic* and `code`. Builds React elements only (no raw HTML),
 * so model or pasted text cannot inject markup.
 */
export function Markdown({ text }: { text: string }) {
  return <div className="md">{blocks(text.replace(/\r\n?/g, "\n"))}</div>;
}

const INLINE = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`)/g;

function inline(s: string): ReactNode[] {
  return s.split(INLINE).map((part, i) => {
    if (/^(\*\*|__).+\1$/.test(part)) return <strong key={i}>{inline(part.slice(2, -2))}</strong>;
    if (/^`.+`$/.test(part)) return <code key={i}>{part.slice(1, -1)}</code>;
    if (/^([*_]).+\1$/.test(part)) return <em key={i}>{part.slice(1, -1)}</em>;
    return part;
  });
}

const BULLET = /^\s*[-*+•]\s+/;
const NUMBERED = /^\s*\d+[.)]\s+/;
const HEADING = /^\s*(#{1,6})\s(.*)$/;
const isRule = (line: string) => /^([-*_])\1{2,}$/.test(line.replace(/\s/g, ""));
const isListItem = (line: string) => BULLET.test(line) || NUMBERED.test(line);
const isTableRow = (line: string) => {
  const t = line.trim();
  return t.length > 1 && t.startsWith("|") && t.endsWith("|");
};
/** The `| --- | :-: |` line under a table header. */
const isTableRule = (line: string) => /^[\s|:-]+$/.test(line) && /^[\s:-]+\|/.test(line.trim().replace(/^\|/, ""));
const cells = (row: string) => row.trim().slice(1, -1).split("|").map((c) => c.trim());

/** Heading text without the optional closing hashes. */
function headingText(raw: string): string {
  let text = raw.trimEnd();
  while (text.endsWith("#")) text = text.slice(0, -1);
  return text.trim();
}

/** A parsed block and the index of the first line after it. */
type Block = { node: ReactNode; next: number };

function list(lines: string[], start: number, key: number): Block {
  const ordered = NUMBERED.test(lines[start]);
  const marker = ordered ? NUMBERED : BULLET;
  const items: string[] = [];
  let i = start;
  for (; i < lines.length; i++) {
    const line = lines[i];
    if (marker.test(line)) items.push(line.replace(marker, ""));
    // An indented line continues the item above it.
    else if (/^\s{2,}\S/.test(line) && !isListItem(line)) items[items.length - 1] += " " + line.trim();
    else break;
  }
  const lis = items.map((it, j) => <li key={j}>{inline(it)}</li>);
  return { node: ordered ? <ol key={key}>{lis}</ol> : <ul key={key}>{lis}</ul>, next: i };
}

function table(lines: string[], start: number, key: number): Block {
  const head = cells(lines[start]);
  const rows: string[][] = [];
  let i = start + 2;
  while (i < lines.length && isTableRow(lines[i])) rows.push(cells(lines[i++]));
  const node = (
    <div key={key} className="md-table">
      <table>
        <thead>
          <tr>{head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, j) => (
            <tr key={j}>{r.map((c, k) => <td key={k}>{inline(c)}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
  return { node, next: i };
}

function paragraph(lines: string[], start: number, key: number): Block {
  const para = [lines[start].trim()];
  let i = start + 1;
  while (i < lines.length && lines[i].trim() && !HEADING.test(lines[i]) && !isListItem(lines[i]) && !isTableRow(lines[i])) para.push(lines[i++].trim());
  return { node: <p key={key}>{para.flatMap((l, j) => (j ? [<br key={`b${j}`} />, ...inline(l)] : inline(l)))}</p>, next: i };
}

function block(lines: string[], i: number, key: number): Block {
  const line = lines[i];
  const heading = HEADING.exec(line);
  if (heading) {
    const level = Math.min(6, Math.max(3, heading[1].length + 1));
    const Tag = `h${level}` as "h3" | "h4" | "h5" | "h6";
    return { node: <Tag key={key}>{inline(headingText(heading[2]))}</Tag>, next: i + 1 };
  }
  if (isRule(line)) return { node: <hr key={key} />, next: i + 1 };
  if (isListItem(line)) return list(lines, i, key);
  if (isTableRow(line) && i + 1 < lines.length && isTableRule(lines[i + 1])) return table(lines, i, key);
  return paragraph(lines, i, key);
}

function blocks(text: string): ReactNode[] {
  const lines = text.split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    if (!lines[i].trim()) {
      i++;
      continue;
    }
    const { node, next } = block(lines, i, out.length);
    out.push(node);
    i = next;
  }
  return out;
}
