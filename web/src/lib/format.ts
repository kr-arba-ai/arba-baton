/** 사람이 읽을 글로 바꾸기. */

export function duration(ms: number): string {
  if (ms < 950) return `${Math.max(0, Math.round(ms))}ms`;
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}초`;
  const seconds = Math.round(ms / 1000);
  if (seconds < 60) return `${seconds}초`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return seconds % 60 ? `${minutes}분 ${seconds % 60}초` : `${minutes}분`;
  return minutes % 60 ? `${Math.floor(minutes / 60)}시간 ${minutes % 60}분` : `${Math.floor(minutes / 60)}시간`;
}

/** 두 시각 사이. 끝나지 않았으면 지금까지. */
export function between(start: string | null, end: string | null, now = Date.now()): number {
  if (!start) return 0;
  return Math.max(0, (end ? Date.parse(end) : now) - Date.parse(start));
}

export function tokens(n: number): string {
  if (n < 1000) return String(n);
  if (n < 100_000) return `${(n / 1000).toFixed(1).replace(/\.0$/, "")}k`;
  if (n < 1_000_000) return `${Math.round(n / 1000)}k`;
  return `${(n / 1_000_000).toFixed(2).replace(/\.?0+$/, "")}M`;
}

export function money(usd: number): string {
  if (usd === 0) return "$0";
  if (usd < 0.0001) return "<$0.0001";
  if (usd < 0.01) return `$${usd.toFixed(4)}`;
  if (usd < 1) return `$${usd.toFixed(3)}`;
  return `$${usd.toFixed(2)}`;
}

export function bytes(n: number): string {
  if (n < 1024) return `${n}B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)}KB`;
  return `${(n / 1024 ** 2).toFixed(1)}MB`;
}

const relative = new Intl.RelativeTimeFormat("ko", { numeric: "auto" });
const monthDay = new Intl.DateTimeFormat("ko", { month: "long", day: "numeric" });
const full = new Intl.DateTimeFormat("ko", { dateStyle: "medium", timeStyle: "short" });
const clockTime = new Intl.DateTimeFormat("ko", { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });

export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.round((Date.parse(iso) - now) / 60_000);
  if (minutes > -1) return "방금";
  if (minutes > -60) return relative.format(minutes, "minute");
  if (minutes > -60 * 24) return relative.format(Math.round(minutes / 60), "hour");
  if (minutes > -60 * 24 * 7) return relative.format(Math.round(minutes / 60 / 24), "day");
  return monthDay.format(new Date(iso));
}

export const dateTime = (iso: string) => full.format(new Date(iso));
export const clock = (iso: string) => clockTime.format(new Date(iso));

/** `claude-code:claude-opus-5-6` → `Claude Opus 5.6`, `strata:qwen4-35b-a3b-ud-q4_k_xl` → `Qwen4 35B A3B` */
export function modelName(spec: string): string {
  if (!spec) return "";
  if (spec.startsWith("demo:")) return "데모 모델";
  const name = spec.slice(spec.indexOf(":") + 1);
  const claude = name.match(/^claude-([a-z]+)-(\d+)(?:-(\d+))?$/);
  if (claude) return `Claude ${words(claude[1])} ${claude[2]}${claude[3] ? `.${claude[3]}` : ""}`;
  const gpt = name.match(/^gpt-([\d.]+)((?:-[a-z]+)*)$/);
  if (gpt) return `GPT-${gpt[1]}${words(gpt[2])}`;
  const gemini = name.match(/^gemini((?:-[a-z\d.]+)+)$/);
  if (gemini) return `Gemini${words(gemini[1])}`;
  // 로컬 모델은 파일 이름이 그대로 온다. 뒤에 붙은 압축 방식은 떼고 크기를 대문자로 쓴다
  const local = name.match(/^([a-z][a-z\d.]*(?:-[a-z\d.]+)*?)(?:-ud)?-i?q\d\w*$/);
  if (local) return words(local[1]).replace(/\b[A-Z]?\d+b\b/g, (size) => size.toUpperCase());
  return name;
}

/** `-4-hydrogen` → ` 4 Hydrogen` */
const words = (name = "") => name.replaceAll("-", " ").replace(/\b[a-z]/g, (c) => c.toUpperCase());

export const percent = (ratio: number) => `${Math.round(ratio * 100)}%`;
export const number = new Intl.NumberFormat("ko").format;
