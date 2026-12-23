const ITEM = /^([-*+]|\d+[.)])\s/;

/**
 * 마크다운을 덩어리로 나눈다.
 *
 * 모델이 글을 쓰는 동안 전체를 매번 다시 해석하면 글이 길어질수록 느려진다. 덩어리로 나누면 마지막 덩어리만 다시 그린다.
 * 코드 블록 안의 빈 줄에서는 나누지 않는다. 들여쓴 줄과 목록 다음에 오는 목록은 앞의 것에 이어진 것이므로 붙여 둔다.
 */
export function splitBlocks(text: string): string[] {
  const blocks: string[] = [];
  let current: string[] = [];
  let fence = "";
  let blank = false;
  let item = false; // 들여쓰지 않은 마지막 줄이 목록의 항목이었나
  for (const line of text.split("\n")) {
    const mark = line.match(/^\s*(`{3,}|~{3,})/)?.[1];
    const indented = /^\s/.test(line);
    if (blank && !fence && line.trim() && !indented && !(item && ITEM.test(line))) {
      blocks.push(current.join("\n"));
      current = [];
    }
    if (mark && !fence) fence = mark;
    else if (mark && mark[0] === fence[0] && mark.length >= fence.length && line.trim() === mark) fence = "";
    current.push(line);
    blank = !line.trim();
    if (!blank && !indented) item = !fence && ITEM.test(line);
  }
  if (current.some((line) => line.trim())) blocks.push(current.join("\n"));
  return blocks;
}
