import { createContext, memo, type ReactNode, use, useMemo } from "react";
import Render, { type Components } from "react-markdown";
import { Link } from "react-router";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/cn";
import { splitBlocks } from "@/lib/markdown";
import { CodeBlock } from "./code";

/** 글에 적힌 파일 이름을 눌러 열 수 있게 하는 곳(작업 화면)에서 채운다. */
export interface FileLinks {
  /** 적힌 이름이 가리키는 파일의 경로. 없거나 여럿이면 undefined. */
  find: (name: string) => string | undefined;
  open: (path: string) => void;
}
export const FileLinksContext = createContext<FileLinks | null>(null);

/** `#cite/3`으로 이어 둔 근거 번호를 그리는 법. 근거가 있는 글(지식 화면)에서 채운다. */
export const CiteContext = createContext<((n: number) => ReactNode) | null>(null);

const components: Components = {
  a: ({ node: _, href = "", ...rest }) => {
    const cite = use(CiteContext);
    const n = href.match(/^#cite\/(\d+)$/)?.[1];
    if (cite && n) return cite(Number(n));
    if (href.startsWith("/knowledge?")) return <Link to={href} {...rest} />; // 에이전트가 등록한 문서를 출처로 적은 것
    return <a target="_blank" rel="noreferrer" href={href} {...rest} />;
  },
  // 위키가 문서끼리 다른 말을 함께 적어 둔 자리(`> **어긋남** …`). 긴 글에서도 바로 눈에 띄게 한다
  blockquote: ({ node, children }) => {
    const said = node?.children.find((child) => child.type === "element");
    const first = said?.children[0];
    const word = first?.type === "element" && first.tagName === "strong" ? first.children[0] : undefined;
    const conflict = word?.type === "text" && word.value.startsWith("어긋남");
    return <blockquote className={conflict ? "conflict" : undefined}>{children}</blockquote>;
  },
  pre: ({ children }) => {
    const code = (children as { props?: { className?: string; children?: string } })?.props;
    const language = code?.className?.match(/language-([\w+#-]+)/)?.[1];
    return <CodeBlock code={String(code?.children ?? "").replace(/\n$/, "")} language={language} />;
  },
  code: ({ children }) => {
    const links = use(FileLinksContext);
    const path = typeof children === "string" ? links?.find(children) : undefined;
    if (!path) return <code>{children}</code>;
    return (
      <button type="button" title="파일 열기" onClick={() => links?.open(path)} className="cursor-pointer hover:underline">
        <code>{children}</code>
      </button>
    );
  },
};

const Block = memo(({ text }: { text: string }) => (
  <Render remarkPlugins={[[remarkGfm, { singleTilde: false }]]} components={components}>
    {text}
  </Render>
));

/** 한두 문장짜리 글. 파일 이름처럼 `이렇게` 적은 것만 코드로 보여 준다. */
export const Inline = ({ text }: { text: string }) =>
  text.split(/`([^`\n]+)`/).map((part, i) =>
    i % 2 ? (
      <code key={i} className="rounded-[5px] bg-sunken px-1 font-mono text-[0.9em]">
        {part}
      </code>
    ) : (
      part
    ),
  );

/** 모델이 쓴 글. HTML 태그는 글자로만 보이고 실행되지 않는다. */
export function Markdown({ text, typing, className }: { text: string; typing?: boolean; className?: string }) {
  const blocks = useMemo(() => splitBlocks(text), [text]);
  return (
    <div className={cn("prose", className)}>
      {blocks.map((block, i) => (
        <Block key={i} text={block} />
      ))}
      {typing && <span aria-hidden className="ml-0.5 inline-block h-[1.05em] w-0.5 animate-caret bg-blue align-text-bottom" />}
    </div>
  );
}
