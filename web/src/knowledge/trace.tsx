import { RunContext, useFollow } from "@/run/store";
import { TraceTab } from "@/run/trace";
import { Loading, Problem } from "@/ui/display";
import { Dialog } from "@/ui/overlay";

/** 지식에 답하거나 위키를 정리하면서 모델을 어떻게 불렀는지. */
export function TraceDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { store, error } = useFollow(id);
  return (
    <Dialog open wide onClose={onClose} title="모델 호출 기록" description="누르면 무엇을 보내고 무엇을 받았는지 볼 수 있습니다.">
      {error && <Problem error={error} />}
      {!store && !error && <Loading />}
      {store && (
        <RunContext value={store}>
          <TraceTab />
        </RunContext>
      )}
    </Dialog>
  );
}
