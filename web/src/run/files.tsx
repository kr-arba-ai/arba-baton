import { useQuery } from "@tanstack/react-query";
import {
  Code2,
  Download,
  ExternalLink,
  Eye,
  File,
  FileCode,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  Image,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { api, fileUrl } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bytes } from "@/lib/format";
import { languageOf } from "@/lib/highlight";
import type { FileInfo } from "@/lib/types";
import { Code, CopyButton } from "@/parts/code";
import { Markdown } from "@/parts/markdown";
import { Button, IconButton } from "@/ui/button";
import { Empty, Loading, Problem } from "@/ui/display";
import { Segmented } from "@/ui/form";
import { Sheet } from "./sheet";
import { useRun } from "./store";
import { useView } from "./view";

const MAX_TEXT = 1_500_000;
const TABLE = /\.(csv|tsv)$/i;

/** 작업 폴더의 파일과 미리보기. */
export function FilesTab() {
  const runId = useRun((s) => s.run.id);
  // 파일을 쓰거나 명령을 실행했거나 단계가 끝나면 목록을 새로 받는다
  const version = useRun((s) => countChanges(s.feeds));
  const { file, openFile } = useView();
  const {
    data: files,
    error,
    refetch,
  } = useQuery({
    queryKey: ["files", runId, version],
    queryFn: () => api.files(runId),
    placeholderData: (before) => before,
  });
  if (error)
    return (
      <div className="p-4">
        <Problem error={error} retry={refetch} />
      </div>
    );
  if (!files) return <Loading />;
  if (!files.length)
    return (
      <Empty icon={<FolderOpen />} title="아직 파일이 없습니다">
        에이전트가 만든 파일과 붙인 파일이 이곳에 보입니다.
      </Empty>
    );
  const shown = files.find((f) => f.path === file) ?? pickFirst(files);
  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 items-center gap-2 border-line border-b px-3 py-2">
        <ul className="flex min-w-0 flex-1 gap-1 overflow-x-auto">
          {files.map((f) => {
            const Icon = iconOf(f);
            return (
              <li key={f.path}>
                <button
                  type="button"
                  title={`${f.path} · ${bytes(f.size)}`}
                  aria-current={f === shown}
                  onClick={() => openFile(f.path)}
                  className={cn(
                    "flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 text-ink-2 text-sm hover:bg-hover",
                    f === shown && "bg-sunken font-medium text-ink",
                  )}
                >
                  <Icon className="size-4 text-ink-3" />
                  {f.path}
                </button>
              </li>
            );
          })}
        </ul>
        <IconButton label="작업 폴더 열기" onClick={() => api.openFolder(runId)}>
          <FolderOpen />
        </IconButton>
      </div>
      {shown && <Preview key={shown.path} runId={runId} file={shown} />}
    </div>
  );
}

const countChanges = (feeds: Record<string, { kind: string }[]>) =>
  Object.values(feeds)
    .flat()
    .filter((e) => e.kind === "file" || e.kind === "check").length;

/** 처음에는 결과물로 보이는 것을 연다. 붙인 파일이나 메모보다 웹 페이지와 문서가 먼저다. */
function pickFirst(files: FileInfo[]): FileInfo | undefined {
  const rank = (f: FileInfo) =>
    f.path.startsWith("inputs/") ? 9 : f.path.endsWith(".html") ? 0 : f.path.includes("/") ? 3 : f.path.endsWith(".md") ? 1 : 2;
  return [...files].sort((a, b) => rank(a) - rank(b))[0];
}

function iconOf(file: FileInfo): LucideIcon {
  if (file.type.startsWith("image/")) return Image;
  if (TABLE.test(file.path)) return FileSpreadsheet;
  if (file.path.endsWith(".md") || file.type === "text/plain") return FileText;
  return languageOf(file.path) ? FileCode : File;
}

function Preview({ runId, file }: { runId: string; file: FileInfo }) {
  const isHtml = /\.html?$/i.test(file.path);
  const isMarkdown = /\.md$/i.test(file.path);
  const isTable = TABLE.test(file.path);
  const isImage = file.type.startsWith("image/");
  const isText = /^text\/|json|javascript|xml/.test(file.type) || languageOf(file.path) !== null;
  const [mode, setMode] = useState<"view" | "source">("view");
  const url = `${fileUrl(runId, file.path)}?v=${file.modified}`;
  const both = isHtml || isMarkdown || isTable;
  const asText = (isText || both) && !(isHtml && mode === "view") && file.size < MAX_TEXT;
  const { data: text, error } = useQuery({
    queryKey: ["file", runId, file.path, file.modified],
    queryFn: async () => {
      const response = await fetch(url);
      if (!response.ok) throw new Error("파일을 읽지 못했습니다");
      return response.text();
    },
    enabled: asText,
  });
  return (
    <>
      <div className="flex h-11 shrink-0 items-center gap-1.5 border-line border-b px-3">
        <span className="min-w-0 flex-1 truncate text-ink-3 text-xs">
          {file.path} · {bytes(file.size)}
        </span>
        {both && (
          <Segmented
            label="보는 방법"
            value={mode}
            onChange={setMode}
            choices={[
              { value: "view", label: <Eye className="mx-auto size-4" aria-label="보기" /> },
              { value: "source", label: <Code2 className="mx-auto size-4" aria-label="소스" /> },
            ]}
          />
        )}
        {text !== undefined && <CopyButton text={text} label="내용 복사" size="md" />}
        {(isHtml || isImage) && (
          <IconButton label="새 탭에서 열기" onClick={() => window.open(fileUrl(runId, file.path), "_blank", "noopener")}>
            <ExternalLink />
          </IconButton>
        )}
        <IconButton label="내려받기" onClick={() => window.open(fileUrl(runId, file.path, true), "_self")}>
          <Download />
        </IconButton>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        {error && (
          <div className="p-4">
            <Problem error={error} />
          </div>
        )}
        {isHtml && mode === "view" && (
          // 에이전트가 만든 페이지는 이 앱의 쿠키와 API에 닿지 못하게 가둔다. 서버도 같은 제한을 응답에 붙인다.
          <iframe title={file.path} src={url} sandbox="allow-scripts allow-modals" className="h-full w-full bg-white" />
        )}
        {isImage && (
          <div className="flex min-h-full items-center justify-center bg-sunken p-6">
            <img src={url} alt={file.path} className="max-w-full" />
          </div>
        )}
        {text !== undefined && isMarkdown && mode === "view" && <Markdown text={text} className="mx-auto max-w-3xl px-6 py-5" />}
        {text !== undefined && isTable && mode === "view" && (
          <Sheet text={text} separator={/tsv$/i.test(file.path) ? "\t" : ","} />
        )}
        {text !== undefined && asText && !(both && mode === "view") && (
          <Code code={text} language={file.path} numbers className="px-4 py-3" />
        )}
        {!isHtml && !isImage && !asText && (
          <Empty
            icon={<File />}
            title="미리 볼 수 없는 파일입니다"
            action={
              <Button icon={<Download />} onClick={() => window.open(fileUrl(runId, file.path, true), "_self")}>
                내려받기
              </Button>
            }
          />
        )}
      </div>
    </>
  );
}
