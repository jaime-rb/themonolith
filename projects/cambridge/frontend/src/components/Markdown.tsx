import { Fragment, type ReactNode } from "react";

/**
 * Minimal markdown renderer for generated explanations.
 *
 * A generated grammar explanation is prose with headings, bold, lists and the
 * occasional table — not arbitrary markdown, and certainly not HTML. It is
 * rendered as React elements rather than injected as HTML because the text comes
 * from a model: `dangerouslySetInnerHTML` would make a model mistake into an
 * injection vector.
 *
 * Anything this renderer does not understand is shown as plain text. That is
 * deliberate: losing the emphasis on one word is a small cost, silently dropping
 * a sentence would not be.
 */

/**
 * Split a line into bold/italic/code spans.
 *
 * A single regex pass cannot do this: explanations wrap a bold structure in an
 * italic sentence — `*She **is studying** now.*` — and the naive pattern stopped
 * at the first asterisk of the bold pair, leaving stray `*` on screen. This
 * scanner reads markers in order, allows the two to nest, and recurses into the
 * content so both render.
 */
function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let buffer = "";
  let index = 0;
  let produced = 0;

  const flush = () => {
    if (buffer) {
      nodes.push(buffer);
      buffer = "";
    }
  };

  while (index < text.length) {
    const char = text[index];

    if (text.slice(index, index + 2) === "**") {
      const end = text.indexOf("**", index + 2);
      if (end > index + 2) {
        const key = `${keyPrefix}-b${produced++}`;
        flush();
        nodes.push(<strong key={key}>{inline(text.slice(index + 2, end), key)}</strong>);
        index = end + 2;
        continue;
      }
    }

    if (char === "`") {
      const end = text.indexOf("`", index + 1);
      if (end > index + 1) {
        const key = `${keyPrefix}-c${produced++}`;
        flush();
        nodes.push(<code key={key}>{text.slice(index + 1, end)}</code>);
        index = end + 1;
        continue;
      }
    }

    if (char === "*" || char === "_") {
      // Only a marker that is not part of a pair can close a span, so the
      // asterisks of a nested **bold** are stepped over rather than mistaken for
      // the end of the italic.
      let end = -1;
      for (let probe = index + 1; probe < text.length; probe += 1) {
        if (text[probe] !== char) continue;
        if (text[probe - 1] === char || text[probe + 1] === char) continue;
        end = probe;
        break;
      }
      if (end > index + 1) {
        const key = `${keyPrefix}-e${produced++}`;
        flush();
        nodes.push(<em key={key}>{inline(text.slice(index + 1, end), key)}</em>);
        index = end + 1;
        continue;
      }
    }

    buffer += char;
    index += 1;
  }

  flush();
  return nodes;
}

function cells(line: string): string[] {
  return line
    .replace(/^\s*\|/, "")
    .replace(/\|\s*$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

/** A table separator looks like |---|---| and carries no content. */
function isSeparator(line: string): boolean {
  return /^\s*\|?[\s:-]*-[\s|:-]*$/.test(line) && line.includes("-");
}

function isTableStart(lines: string[], index: number): boolean {
  return (
    lines[index]?.includes("|") === true &&
    index + 1 < lines.length &&
    isSeparator(lines[index + 1])
  );
}

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    const trimmed = line.trim();

    if (!trimmed) {
      index += 1;
      continue;
    }

    // Headings. The prompt asks for "### N. Section", so anything from # to ####
    // is rendered one level deeper than a page heading.
    const heading = /^(#{1,4})\s+(.*)$/.exec(trimmed);
    if (heading) {
      // "### Section" is a third-level heading; inside a page that already has an
      // h1 and h2, that reads as an h4. Off-by-one here made every section title
      // look like small print.
      const depth = heading[1].length;
      const content = inline(heading[2], `h${index}`);
      blocks.push(
        depth <= 2 ? (
          <h3 key={index}>{content}</h3>
        ) : depth === 3 ? (
          <h4 key={index}>{content}</h4>
        ) : (
          <h5 key={index}>{content}</h5>
        ),
      );
      index += 1;
      continue;
    }

    if (isTableStart(lines, index)) {
      const headers = cells(lines[index]);
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim()) {
        rows.push(cells(lines[index]));
        index += 1;
      }
      blocks.push(
        <div className="markdown__table" key={index}>
          <table>
            <thead>
              <tr>
                {headers.map((header, column) => (
                  <th key={column}>{inline(header, `th${index}-${column}`)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  {row.map((cell, column) => (
                    <td key={column}>{inline(cell, `td${rowIndex}-${column}`)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    const unordered = /^[-*+]\s+(.*)$/.exec(trimmed);
    if (unordered) {
      const items: string[] = [];
      while (index < lines.length) {
        const match = /^[-*+]\s+(.*)$/.exec(lines[index].trim());
        if (!match) break;
        items.push(match[1]);
        index += 1;
      }
      blocks.push(
        <ul key={index}>
          {items.map((item, itemIndex) => (
            <li key={itemIndex}>{inline(item, `li${index}-${itemIndex}`)}</li>
          ))}
        </ul>,
      );
      continue;
    }

    const ordered = /^\d+[.)]\s+(.*)$/.exec(trimmed);
    if (ordered) {
      const items: string[] = [];
      while (index < lines.length) {
        const match = /^\d+[.)]\s+(.*)$/.exec(lines[index].trim());
        if (!match) break;
        items.push(match[1]);
        index += 1;
      }
      blocks.push(
        <ol key={index}>
          {items.map((item, itemIndex) => (
            <li key={itemIndex}>{inline(item, `oli${index}-${itemIndex}`)}</li>
          ))}
        </ol>,
      );
      continue;
    }

    // Paragraph: consecutive plain lines belong together, as in markdown.
    const paragraph: string[] = [];
    while (index < lines.length) {
      const current = lines[index].trim();
      if (
        !current ||
        /^#{1,4}\s/.test(current) ||
        /^[-*+]\s/.test(current) ||
        /^\d+[.)]\s/.test(current) ||
        isTableStart(lines, index)
      ) {
        break;
      }
      paragraph.push(current);
      index += 1;
    }
    blocks.push(
      <p key={index}>{inline(paragraph.join(" "), `p${index}`)}</p>,
    );
  }

  return <div className="markdown">{blocks.map((block, key) => (
    <Fragment key={key}>{block}</Fragment>
  ))}</div>;
}
