import { ArrowUp, FileText, LoaderCircle, Paperclip, X } from "lucide-react";
import { type ClipboardEvent, type DragEvent, type KeyboardEvent, type ReactNode, type RefObject, useRef, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { bytes } from "@/lib/format";
import { IconButton } from "@/ui/button";
import { Tip } from "@/ui/overlay";

interface Attachment {
  key: string;
  name: string;
  size: number;
  id?: string; // 다 올라간 뒤에 생긴다
}

const MAX_FILE = 50_000_000;

export function Composer({
  value,
  onChange,
  onSubmit,
  placeholder,
  label,
  autoFocus,
  busy,
  disabled,
  rows = 1,
  noFiles,
  children,
  inputRef,
}: {
  value: string;
  onChange: (text: string) => void;
  /** 보내고 나서 끝나면 붙인 파일을 비운다. */
  onSubmit: (message: string, files: string[]) => Promise<unknown>;
  placeholder: string;
  label: string;
  autoFocus?: boolean;
  busy?: boolean;
  disabled?: boolean;
  rows?: number;
  /** 글로만 답하는 자리(승인 요청의 답) */
  noFiles?: boolean;
  children?: ReactNode;
  inputRef?: RefObject<HTMLTextAreaElement | null>;
}) {
  const [files, setFiles] = useState<Attachment[]>([]);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const uploading = files.some((f) => !f.id);
  const ready = Boolean(value.trim()) && !busy && !disabled && !uploading;

  const attach = (picked: File[]) => {
    if (noFiles) return;
    for (const file of picked) {
      if (file.size > MAX_FILE) {
        toast.error(`${file.name}: 50MB까지 붙일 수 있습니다`);
        continue;
      }
      const key = crypto.randomUUID();
      setFiles((now) => [...now, { key, name: file.name, size: file.size }]);
      api.upload([file]).then(
        ([saved]) => setFiles((now) => now.map((f) => (f.key === key ? { ...f, id: saved?.id } : f))),
        (error: Error) => {
          setFiles((now) => now.filter((f) => f.key !== key));
          toast.error(`${file.name}: ${error.message}`);
        },
      );
    }
  };
  const submit = async () => {
    if (!ready) return;
    try {
      await onSubmit(
        value.trim(),
        files.flatMap((f) => f.id ?? []),
      );
      setFiles([]);
    } catch {
      // 실패는 부른 쪽이 알린다. 쓰던 글과 붙인 파일은 그대로 남는다
    }
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // 한글을 조합하는 중의 Enter는 글자를 마무리하는 것이지 보내는 것이 아니다
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    submit();
  };
  const onPaste = (event: ClipboardEvent) => {
    const pasted = [...event.clipboardData.files];
    if (!pasted.length) return;
    event.preventDefault();
    attach(pasted);
  };
  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    attach([...event.dataTransfer.files]);
  };

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: 파일을 끌어다 놓는 자리. 단추로도 붙일 수 있다
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
      className={cn(
        "relative rounded-xl border border-line-strong bg-surface shadow-card transition-[border-color,box-shadow] focus-within:border-ink-3 focus-within:shadow-pop",
        dragging && "border-blue ring-3 ring-blue/20",
      )}
    >
      <textarea
        ref={inputRef}
        rows={1}
        value={value}
        autoFocus={autoFocus}
        aria-label={label}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        style={{ minHeight: `calc(${rows} * 1.625em + 1.25rem)` }}
        className="field-sizing-content block max-h-[40dvh] w-full resize-none bg-transparent px-4 pt-3.5 pb-1.5 leading-relaxed outline-none placeholder:text-ink-3"
      />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-2 px-3 pt-1 pb-1.5">
          {files.map((file) => (
            <li
              key={file.key}
              className="flex h-8 items-center gap-2 rounded-md border border-line bg-sunken pr-1 pl-2.5 text-sm"
            >
              {file.id ? <FileText className="size-4 text-ink-3" /> : <LoaderCircle className="size-4 animate-spin text-ink-3" />}
              <span className="max-w-48 truncate">{file.name}</span>
              <span className="text-ink-3 text-xs">{bytes(file.size)}</span>
              <button
                type="button"
                aria-label={`${file.name} 빼기`}
                onClick={() => setFiles((now) => now.filter((f) => f.key !== file.key))}
                className="flex size-6 items-center justify-center rounded-[6px] text-ink-3 hover:bg-hover hover:text-ink"
              >
                <X className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex items-center gap-1 px-2 pb-2">
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          onChange={(e) => {
            attach([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
        {!noFiles && (
          <IconButton label="파일 붙이기" onClick={() => picker.current?.click()}>
            <Paperclip />
          </IconButton>
        )}
        <div className="flex min-w-0 flex-1 items-center gap-0.5">{children}</div>
        <Tip text="보내기 (Enter)">
          <button
            type="button"
            aria-label="보내기"
            aria-disabled={!ready}
            onClick={submit}
            className={cn(
              "flex size-8.5 shrink-0 items-center justify-center rounded-full bg-ink text-on-ink transition-opacity hover:opacity-85 [&_svg]:size-4.5",
              !ready && "bg-line-strong text-surface hover:opacity-100",
            )}
          >
            {busy ? <LoaderCircle className="animate-spin" /> : <ArrowUp strokeWidth={2.4} />}
          </button>
        </Tip>
      </div>
    </div>
  );
}
