/** 지식 화면의 주소. 에이전트의 도구(server/src/baton/tools/knowledge.py)도 같은 모양으로 적는다. */

const encode = (text: string) => encodeURIComponent(text).replace(/[()]/g, (c) => `%${c.charCodeAt(0).toString(16)}`);

const TABS = ["wiki", "documents", "memories"] as const;
export type Tab = (typeof TABS)[number];
/** 모르는 이름이면 undefined. 그러면 화면이 알아서 고른다. */
export const tabNamed = (name: string | null) => TABS.find((tab) => tab === name);

export const tabUrl = (tab: Tab) => `/knowledge?tab=${tab}`;
export const pageUrl = (title: string) => `/knowledge?page=${encode(title)}`;
export const askUrl = (id: string) => `/knowledge?ask=${id}`;
/** 위키를 정리하면서 부른 모델들의 기록 */
export const traceUrl = (runId: string) => `/knowledge?tab=wiki&trace=${runId}`;
export const documentUrl = (id: string, position?: number) =>
  `/knowledge?doc=${id}${position === undefined ? "" : `&at=${position}`}`;
