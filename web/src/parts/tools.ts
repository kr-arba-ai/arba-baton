import {
  BookOpen,
  Brain,
  FilePen,
  FileSearch,
  FileText,
  FolderOpen,
  Globe,
  LibraryBig,
  type LucideIcon,
  Plug,
  Search,
  SquareTerminal,
} from "lucide-react";

type Args = Record<string, unknown>;
interface ToolLook {
  icon: LucideIcon;
  /** 무엇을 하는지. `doing`은 지금 하는 중일 때의 말이다. */
  what: string;
  doing: string;
  target: (args: Args) => string;
}

const text = (value: unknown) => (typeof value === "string" ? value : "");
const quoted = (value: unknown) => (value ? `‘${value}’` : "");

const TOOLS: Record<string, ToolLook> = {
  list_files: {
    icon: FolderOpen,
    what: "폴더 살펴보기",
    doing: "폴더를 살펴보는 중",
    target: (a) => (a.path === "." ? "" : text(a.path)),
  },
  read_file: { icon: FileText, what: "읽기", doing: "읽는 중", target: (a) => text(a.path) },
  search_files: { icon: FileSearch, what: "파일에서 찾기", doing: "파일에서 찾는 중", target: (a) => quoted(a.pattern) },
  write_file: { icon: FilePen, what: "쓰기", doing: "쓰는 중", target: (a) => text(a.path) },
  edit_file: { icon: FilePen, what: "고치기", doing: "고치는 중", target: (a) => text(a.path) },
  run_command: { icon: SquareTerminal, what: "명령 실행", doing: "명령을 실행하는 중", target: (a) => text(a.command) },
  fetch_url: { icon: Globe, what: "웹 페이지 읽기", doing: "웹 페이지를 읽는 중", target: (a) => text(a.url) },
  web_fetch: { icon: Globe, what: "웹 페이지 읽기", doing: "웹 페이지를 읽는 중", target: (a) => text(a.url) },
  web_search: { icon: Search, what: "웹 검색", doing: "웹에서 찾는 중", target: (a) => quoted(a.query) },
  search_knowledge: { icon: BookOpen, what: "지식에서 찾기", doing: "지식에서 찾는 중", target: (a) => quoted(a.query) },
  read_wiki: { icon: LibraryBig, what: "위키 글 읽기", doing: "위키 글을 읽는 중", target: (a) => quoted(a.title) },
  remember: { icon: Brain, what: "기억하기", doing: "기억하는 중", target: (a) => text(a.fact) },
};

export function toolLook(name: string): ToolLook {
  const known = TOOLS[name];
  if (known) return known;
  const [server, tool] = name.includes("__") ? name.split("__", 2) : ["", name];
  const label = server ? `${server} · ${tool}` : (tool ?? name);
  return {
    icon: Plug,
    what: label,
    doing: `${label} 쓰는 중`,
    target: (a) => text(Object.values(a).find((v) => typeof v === "string")),
  };
}

/** 지금 하는 일 한 줄. 예: `index.html 쓰는 중` */
export function doing(name: string, args: Args): string {
  const { doing, target } = toolLook(name);
  const short = target(args).replace(/^https?:\/\/(www\.)?/, "");
  return name.endsWith("_file") && short ? `${short.split("/").at(-1)} ${doing}` : doing;
}
