import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "@/lib/api";
import type { WikiKind, WikiText } from "@/lib/types";
import { Button } from "@/ui/button";
import { Field, Input, Select, Textarea } from "@/ui/form";
import { Dialog } from "@/ui/overlay";
import { KINDS } from "./kinds";
import { splitNames } from "./text";
import { pageUrl } from "./urls";
import { useRefresh } from "./view";

const BLANK: WikiText = { title: "", kind: "concept", summary: "", aliases: [], body: "" };
const CHOICES = Object.entries(KINDS).map(([value, { label }]) => ({ value: value as WikiKind, label }));

/** 글을 적는 창. 새로 쓸 때와 고칠 때 함께 쓴다. */
export function PageForm({
  name,
  start = BLANK,
  busy,
  onSave,
  onClose,
}: {
  name: string;
  start?: WikiText;
  busy: boolean;
  onSave: (page: WikiText) => void;
  onClose: () => void;
}) {
  const [page, setPage] = useState(start);
  const [names, setNames] = useState(start.aliases.join(", "));
  const set = (change: Partial<WikiText>) => setPage({ ...page, ...change });
  const ready = Boolean(page.title.trim() && page.body.trim());
  return (
    <Dialog
      open
      wide
      dirty={page !== start || names !== start.aliases.join(", ")}
      onClose={onClose}
      title={name}
      footer={
        <>
          <Button look="ghost" onClick={onClose}>
            그만두기
          </Button>
          <Button look="primary" busy={busy} disabled={!ready} onClick={() => onSave({ ...page, aliases: splitNames(names) })}>
            저장
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-[1fr_10rem]">
          <Field label="제목">
            <Input autoFocus maxLength={80} value={page.title} onChange={(e) => set({ title: e.target.value })} />
          </Field>
          <Field label="갈래">
            <Select label="갈래" value={page.kind} onChange={(kind) => set({ kind })} choices={CHOICES} />
          </Field>
        </div>
        <Field label="한 줄 요약" hint="목록에 보입니다">
          <Input maxLength={300} value={page.summary} onChange={(e) => set({ summary: e.target.value })} />
        </Field>
        <Field label="다른 이름" hint="쉼표로 나눕니다. 이 이름으로도 찾고 이을 수 있습니다">
          <Input value={names} onChange={(e) => setNames(e.target.value)} />
        </Field>
        <Field label="본문" hint="마크다운을 쓸 수 있습니다. 다른 글은 [[제목]]으로 잇습니다">
          <Textarea className="min-h-72" value={page.body} onChange={(e) => set({ body: e.target.value })} />
        </Field>
      </div>
    </Dialog>
  );
}

export function NewPage({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const refresh = useRefresh();
  const save = useMutation({
    mutationFn: api.createPage,
    onSuccess: async ({ id }) => {
      await refresh();
      navigate(pageUrl(id));
    },
  });
  return <PageForm name="글 쓰기" busy={save.isPending} onSave={save.mutate} onClose={onClose} />;
}
