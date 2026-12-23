import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useShallow } from "zustand/react/shallow";
import { api } from "@/lib/api";
import type { Approval } from "@/lib/types";
import { useAgentName } from "@/parts/agent";
import { ApprovalCard, replyWith, useDecide } from "@/parts/approval";
import { Composer } from "@/parts/composer";
import { useRun } from "./store";
import { useView } from "./view";

const REPLY: Record<Approval["kind"], string> = {
  plan: "바꾸고 싶은 점을 적으면 계획을 다시 세웁니다",
  tool: "거절하고 다른 방법을 알려 주려면 적어 주세요",
  question: "답을 직접 적기",
  budget: "",
};

/** 대화의 맨 아래. 답을 기다리는 것이 있으면 그 답을, 없으면 이어지는 요청을 받는다. */
export function Dock() {
  const run = useRun((s) => s.run);
  const pending = useRun(useShallow((s) => s.approvals.filter((a) => a.status === "pending")));
  const steps = useRun((s) => s.steps);
  const [text, setText] = useState("");
  const decide = useDecide();
  const send = useMutation({
    mutationFn: ({ message, files }: { message: string; files: string[] }) => api.sendMessage(run.id, message, files),
  });
  const { selectStep } = useView();
  const agentName = useAgentName();

  const first = pending[0];
  const step = steps.find((s) => s.id === first?.step_id);
  const busy = !first && ["queued", "running", "waiting"].includes(run.status);
  const placeholder = first
    ? REPLY[first.kind]
    : busy
      ? "일하는 중입니다. 끝나면 이어서 요청할 수 있습니다"
      : run.status === "paused"
        ? "멈춘 일을 두고 새로 요청하기"
        : "이어서 요청하기";
  const submit = async (message: string, files: string[]) => {
    if (first) await decide.mutateAsync({ id: first.id, decision: replyWith(first.kind, message) });
    else {
      await send.mutateAsync({ message, files });
      selectStep(null);
    }
    setText("");
  };
  return (
    <div className="shrink-0 px-5 pb-4">
      <div className="mx-auto w-full max-w-3xl space-y-2.5">
        {first && (
          <ApprovalCard
            key={first.id}
            approval={first}
            about={[
              step && `${agentName(step.role)} · ${step.title}`,
              pending.length > 1 && `뒤에 ${pending.length - 1}개 더 있습니다`,
            ]
              .filter(Boolean)
              .join(" · ")}
          />
        )}
        {first?.kind !== "budget" && (
          <Composer
            value={text}
            onChange={setText}
            onSubmit={submit}
            label={first ? "글로 답하기" : "이어서 요청하기"}
            placeholder={placeholder}
            noFiles={Boolean(first)}
            busy={send.isPending || decide.isPending}
            disabled={busy}
          />
        )}
      </div>
    </div>
  );
}
