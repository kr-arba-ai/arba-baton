/** 두 글을 견준다. */

export interface Piece {
  kind: "same" | "added" | "removed";
  text: string;
}

/** 가장 긴 공통 부분을 남기고, 나머지를 뺀 것과 더한 것으로 나눈다. */
function align(before: string[], after: string[]): Piece[] {
  const width = after.length + 1;
  const common = new Uint32Array((before.length + 1) * width); // [i, j]부터 끝까지 가장 긴 공통 부분의 길이
  const at = (i: number, j: number) => common[i * width + j] ?? 0;
  for (let i = before.length - 1; i >= 0; i--)
    for (let j = after.length - 1; j >= 0; j--)
      common[i * width + j] = before[i] === after[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));

  const pieces: Piece[] = [];
  let [i, j] = [0, 0];
  while (i < before.length || j < after.length) {
    if (i < before.length && before[i] === after[j]) {
      pieces.push({ kind: "same", text: before[i++] ?? "" });
      j++;
    } else if (j >= after.length || (i < before.length && at(i + 1, j) >= at(i, j + 1)))
      pieces.push({ kind: "removed", text: before[i++] ?? "" });
    else pieces.push({ kind: "added", text: after[j++] ?? "" });
  }
  return pieces;
}

/** 이어진 같은 종류를 하나로 합친다. */
function join(pieces: Piece[]): Piece[] {
  const out: Piece[] = [];
  for (const { kind, text } of pieces) {
    const last = out.at(-1);
    if (last?.kind === kind) last.text += text;
    else out.push({ kind, text });
  }
  return out;
}

const size = (pieces: Piece[]) => pieces.reduce((sum, p) => sum + p.text.length, 0);

/** 조금만 고친 줄은 낱말까지 견준다. 많이 달라진 줄은 낱말로 견주면 읽을 수 없어 통째로 바뀐 것으로 본다. */
function compareLine(before: string, after: string): Piece[][] {
  const words = align(before.split(/(\s+)/), after.split(/(\s+)/));
  const same = size(words.filter((p) => p.kind === "same"));
  if (same * 2 >= Math.max(before.length, after.length)) return [join(words)];
  return [[{ kind: "removed", text: before }], [{ kind: "added", text: after }]];
}

/** 줄마다 무엇이 바뀌었는지. 한 줄은 조각들로 되어 있다. */
export function compare(before: string, after: string): Piece[][] {
  const lines = align(before.split("\n"), after.split("\n"));
  const out: Piece[][] = [];
  let i = 0;
  const take = (kind: Piece["kind"]) => {
    const start = i;
    while (lines[i]?.kind === kind) i++;
    return lines.slice(start, i).map((l) => l.text);
  };
  while (i < lines.length) {
    for (const text of take("same")) out.push([{ kind: "same", text }]);
    const [removed, added] = [take("removed"), take("added")];
    for (let n = 0; n < Math.max(removed.length, added.length); n++) {
      const [old, fresh] = [removed[n], added[n]];
      if (old !== undefined && fresh !== undefined) out.push(...compareLine(old, fresh));
      else out.push([old !== undefined ? { kind: "removed", text: old } : { kind: "added", text: fresh ?? "" }]);
    }
  }
  return out;
}
