import { createContext, memo, use, useMemo } from "react";
import Render, { type Components } from "react-markdown";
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

const components: Components = {
  a: ({ node: _, ...rest }) => <a target="_blank" rel="noreferrer" {...rest} />,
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
