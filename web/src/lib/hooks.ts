import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "./api";
import type { Settings } from "./types";

export const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });

/** 고르는 대로 저장한다. 화면은 먼저 바꾸고, 저장하지 못하면 되돌린다. */
export function useSaveSettings() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: api.saveSettings,
    onMutate: async (values) => {
      await queries.cancelQueries({ queryKey: ["settings"] });
      const before = queries.getQueryData<Settings>(["settings"]);
      if (before) queries.setQueryData<Settings>(["settings"], { ...before, ...values });
      return before;
    },
    onError: (_error, _values, before) => queries.setQueryData(["settings"], before),
    onSettled: (_data, _error, values) => {
      queries.invalidateQueries({ queryKey: ["settings"] });
      if (values.prices) queries.invalidateQueries({ queryKey: ["models"] });
    },
  });
}

export const useModels = () => useQuery({ queryKey: ["models"], queryFn: () => api.models(), staleTime: 60_000 });

/** 켜져 있는 동안 일정한 간격으로 다시 그린다. 걸린 시간을 보여 줄 때 쓴다. */
export function useNow(active: boolean, every = 1000): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!active) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [active, every]);
  return now;
}

export function useMedia(query: string): boolean {
  return useSyncExternalStore(
    (changed) => {
      const media = matchMedia(query);
      media.addEventListener("change", changed);
      return () => media.removeEventListener("change", changed);
    },
    () => matchMedia(query).matches,
  );
}

/** 이 브라우저에 남는 값. 읽지 못하면 처음 값을 쓴다. */
export function useSaved<T>(key: string, initial: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem(`baton.${key}`);
      return saved === null ? initial : (JSON.parse(saved) as T);
    } catch {
      return initial;
    }
  });
  const save = (next: T) => {
    setValue(next);
    try {
      localStorage.setItem(`baton.${key}`, JSON.stringify(next));
    } catch {
      // 저장 공간이 막혀 있어도 이번 화면에서는 그대로 쓴다
    }
  };
  return [value, save];
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}
