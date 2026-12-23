import { useQuery } from "@tanstack/react-query";
import { createContext, use, useEffect, useState } from "react";
import { createStore, type StoreApi, useStore } from "zustand";
import { api } from "@/lib/api";
import type { Run, RunDetail, RunEvent } from "@/lib/types";
import { initial, type RunState, reduce } from "./reducer";
import { listen } from "./stream";

export type RunStore = StoreApi<RunState>;

export const RunContext = createContext<RunStore | null>(null);

export function useRun<T>(select: (state: RunState) => T): T {
  const store = use(RunContext);
  if (!store) throw new Error("RunContext 밖에서 썼습니다");
  return useStore(store, select);
}

/** 사건으로 오지 않는 변화(이름 바꾸기)를 바로 반영한다. */
export function usePatchRun(): (change: Partial<Run>) => void {
  const store = use(RunContext);
  return (change) => store?.setState((state) => ({ run: { ...state.run, ...change } }));
}

/** 작업 하나의 상태를 만들고 실시간 사건을 잇는다. 돌려주는 함수를 부르면 끊는다. */
function followRun(detail: RunDetail): [RunStore, () => void] {
  const store = createStore<RunState>(() => initial(detail));
  let waiting: RunEvent[] = [];
  let timer: ReturnType<typeof setTimeout> | undefined;

  // 글자가 초당 수십 번 온다. 모아서 화면이 그려지는 박자에 맞춰 한 번에 반영한다.
  const flush = () => {
    timer = undefined;
    const events = waiting;
    waiting = [];
    store.setState(reduce(store.getState(), events), true);
  };
  const stop = listen(
    () => `/api/runs/${detail.run.id}/events?after=${store.getState().seq}`,
    (event: RunEvent) => {
      waiting.push(event);
      timer ??= setTimeout(flush, 40);
    },
  );
  return [
    store,
    () => {
      stop();
      clearTimeout(timer);
    },
  ];
}

/** 작업 하나를 열어 두는 동안 따라간다. */
export function useFollow(id: string) {
  // 처음 한 번만 받고 그다음은 실시간으로 따라간다. 남겨 두면 다음에 열 때 지난 상태가 잠깐 보인다.
  const { data, error, refetch } = useQuery({
    queryKey: ["run", id],
    queryFn: () => api.run(id),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
  });
  const [store, setStore] = useState<RunStore | null>(null);
  useEffect(() => {
    if (!data) return;
    const [created, stop] = followRun(data);
    setStore(created);
    return stop;
  }, [data]);
  return { store, error, refetch };
}
