import { KeyRound } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "@/ui/button";
import { Field, Input } from "@/ui/form";

/** `.env`에 접속 키(BATON_ACCESS_TOKEN)를 정해 둔 서버에서만 나온다. */
export function Login() {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await api.login(token.trim());
      location.reload();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem));
      setBusy(false);
    }
  };
  return (
    <div className="flex h-dvh items-center justify-center p-6">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl border border-line bg-surface p-7 shadow-pop">
        <KeyRound className="mb-4 size-7 text-ink-3" />
        <h1 className="mb-1 font-bold text-xl">접속 키가 필요합니다</h1>
        <p className="mb-5 text-ink-2 text-sm">서버의 .env에 적은 BATON_ACCESS_TOKEN 값을 넣어 주세요.</p>
        <Field label="접속 키">
          <Input
            type="password"
            autoComplete="current-password"
            autoFocus
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </Field>
        {error && (
          <p role="alert" className="mt-2 text-red text-sm">
            {error}
          </p>
        )}
        <Button type="submit" look="primary" className="mt-5 w-full" busy={busy} disabled={!token.trim()}>
          들어가기
        </Button>
      </form>
    </div>
  );
}
