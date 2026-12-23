/** 쉼표나 탭으로 나눈 표를 읽는다. 따옴표 안의 쉼표와 줄바꿈은 글의 일부이고, `""`는 따옴표 하나다(RFC 4180). */
export function parseTable(text: string, separator: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  const endCell = () => {
    row.push(cell);
    cell = "";
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i] as string;
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (c === '"' && !cell) quoted = true;
    else if (c === separator) endCell();
    else if (c === "\n") {
      endCell();
      rows.push(row);
      row = [];
    } else if (c !== "\r" || text[i + 1] !== "\n") cell += c;
  }
  if (cell || row.length) {
    endCell();
    rows.push(row);
  }
  return rows.filter((r) => r.length > 1 || r[0]); // 빈 줄은 뺀다
}

/** 숫자, 금액, 비율로만 된 칸인지. 표에서 오른쪽으로 맞춘다. */
export const isNumeric = (cell: string) => /^[-+−]?[$₩€¥]?(\d[\d,]*)(\.\d+)?%?$/.test(cell.trim());
