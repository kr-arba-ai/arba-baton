/**
 * 서버가 보내는 사건(SSE) 듣기.
 *
 * 브라우저는 한 주소에 연결을 여섯 개까지만 연다. 탭마다 두 개씩 열어 두면 세 탭 만에 막힌다. 그래서 모든 작업의 소식은
 * 탭 하나만 받아 나머지에 나눠 주고(Web Locks + BroadcastChannel), 작업 하나의 소식은 보고 있을 때만 받는다.
 */

import type { RunEvent } from "@/lib/types";

const RETRY = 2000;

function open(url: () => string, onEvent: (event: RunEvent) => void, onChange?: (connected: boolean) => void): () => void {
  let source: EventSource | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const connect = () => {
    source = new EventSource(url());
    source.onopen = () => onChange?.(true);
    source.onmessage = (message) => onEvent(JSON.parse(message.data));
    source.onerror = () => {
      onChange?.(false);
      // 보통은 브라우저가 알아서 다시 연결한다. 서버가 오류로 답하면 포기해 버리므로 그때만 직접 다시 연다.
      if (source?.readyState !== EventSource.CLOSED) return;
      source.close();
      timer = setTimeout(connect, RETRY);
    };
  };
  connect();
  return () => {
    clearTimeout(timer);
    source?.close();
  };
}

/** 화면이 보이는 동안만 듣는다. 다시 보이면 `url()`이 알려 주는 곳부터 이어 듣는다. */
export function listen(url: () => string, onEvent: (event: RunEvent) => void): () => void {
  let close: (() => void) | null = null;
  let hiding: ReturnType<typeof setTimeout> | undefined;
  const update = () => {
    clearTimeout(hiding);
    if (!document.hidden) close ??= open(url, onEvent);
    else
      hiding = setTimeout(() => {
        close?.();
        close = null;
      }, 20_000);
  };
  update();
  document.addEventListener("visibilitychange", update);
  return () => {
    document.removeEventListener("visibilitychange", update);
    clearTimeout(hiding);
    close?.();
  };
}

/**
 * 모든 작업의 상태와 승인 요청. 연결이 끊기거나 이어지면 `connection` 사건을 보낸다. 이어졌을 때는 그 사이에 놓친 것이
 * 있을 수 있으니 목록을 새로 받아야 한다.
 */
export function listenAll(onEvent: (event: RunEvent) => void): () => void {
  const connection = (up: boolean): RunEvent => ({ kind: "connection", step_id: null, data: { up } });
  // 이 기능은 localhost나 https에서만 있다. 없으면 탭마다 따로 듣는다.
  if (!navigator.locks)
    return open(
      () => "/api/events",
      onEvent,
      (up) => onEvent(connection(up)),
    );

  const channel = new BroadcastChannel("baton");
  channel.onmessage = (message) => onEvent(message.data);
  const stopped = new AbortController();
  navigator.locks
    .request("baton-events", { signal: stopped.signal }, () => {
      if (stopped.signal.aborted) return; // 차례가 오는 순간 화면을 닫았다
      const share = (event: RunEvent) => {
        onEvent(event);
        channel.postMessage(event);
      };
      const close = open(
        () => "/api/events",
        share,
        (up) => share(connection(up)),
      );
      return new Promise<void>((resolve) => {
        stopped.signal.addEventListener("abort", () => {
          close();
          resolve();
        });
      });
    })
    .catch(() => {}); // 차례가 오기 전에 화면을 닫은 것
  return () => {
    stopped.abort();
    channel.close();
  };
}
