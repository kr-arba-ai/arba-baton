/** 지식 화면의 주소. 에이전트의 도구(server/src/baton/tools/knowledge.py)도 같은 모양으로 적는다. */

const encode = (text: string) => encodeURIComponent(text).replace(/[()]/g, (c) => `%${c.charCodeAt(0).toString(16)}`);

export type Tab = "wiki" | "documents" | "memories";

export const tabUrl = (tab: Tab) => `/knowledge?tab=${tab}`;
export const pageUrl = (title: string) => `/knowledge?page=${encode(title)}`;
export const askUrl = (id: string) => `/knowledge?ask=${id}`;
/** 위키를 정리하면서 부른 모델들의 기록 */
export const traceUrl = (runId: string) => `/knowledge?tab=wiki&trace=${runId}`;
export const documentUrl = (id: string, position?: number) =>
  `/knowledge?doc=${id}${position === undefined ? "" : `&at=${position}`}`;
