import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { cn } from "@/lib/cn";
import { highlight, languageOf } from "@/lib/highlight";
import { IconButton } from "@/ui/button";

const MAX_COLORED = 200_000; // 이보다 긴 글을 색칠하면 화면이 멈칫한다

/** 색칠한 코드. 색칠이 끝나기 전에는 맨 글을 보여 주므로 화면이 흔들리지 않는다. */
export function Code({
  code,
  language,
  numbers,
  className,
}: {
  code: string;
  language?: string;
  numbers?: boolean;
  className?: string;
}) {
  const [html, setHtml] = useState("");
  const lang = language ? languageOf(language) : null;
  useEffect(() => {
    let current = true;
    if (lang && code.length < MAX_COLORED) {
      highlight(code, lang).then(
        (result) => current && setHtml(result),
        () => {}, // 색칠하지 못하면 맨 글로 남긴다
      );
    } else setHtml("");
    return () => {
      current = false;
    };
  }, [code, lang]);

  const lines = numbers ? code.split("\n").length : 0;
  return (
    <div className={cn("flex font-mono text-[12.5px] leading-[1.65]", className)}>
      {numbers && (
        <pre
          aria-hidden
          className="tabular sticky left-0 select-none border-line border-r bg-surface pr-3 text-right text-ink-3/70"
        >
          {Array.from({ length: lines }, (_, i) => i + 1).join("\n")}
        </pre>
      )}
      {html ? (
        // biome-ignore lint/security/noDangerouslySetInnerHtml: shiki가 코드를 이스케이프해서 만든 HTML이다
        <div className={cn("min-w-0 flex-1 [&_pre]:min-w-max", numbers && "pl-4")} dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <pre className={cn("min-w-0 flex-1", numbers && "pl-4")}>{code}</pre>
      )}
    </div>
  );
}

export function CopyButton({ text, label = "복사", size = "sm" }: { text: string; label?: string; size?: "sm" | "md" }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <IconButton label={copied ? "복사했습니다" : label} size={size} onClick={copy}>
      {copied ? <Check className="text-green" /> : <Copy />}
    </IconButton>
  );
}

/** `wrap`이면 긴 줄을 접어 모두 보여 준다. 허락하기 전에 다 읽어야 하는 명령에 쓴다. */
export function CodeBlock({ code, language, wrap }: { code: string; language?: string; wrap?: boolean }) {
  return (
    <div className="group relative my-3 overflow-hidden rounded-lg border border-line bg-sunken">
      <div className="absolute top-1.5 right-1.5 rounded-md bg-sunken opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
        <CopyButton text={code} label="코드 복사" />
      </div>
      <div className="overflow-x-auto px-4 py-3">
        <Code
          code={code}
          language={language}
          className={wrap ? "[&_pre]:!min-w-0 [&_pre]:!whitespace-pre-wrap [&_pre]:break-all" : undefined}
        />
      </div>
    </div>
  );
}
