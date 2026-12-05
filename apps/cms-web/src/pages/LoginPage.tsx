import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { fetchCsrf, startTelegramLogin } from "@/lib/authApi";
import {
  authStatusToMessage,
  describeAuthError,
  parseInvitationToken,
  stripFragment,
} from "@/lib/authContract";

type Phase = "idle" | "starting" | "error";

export function LoginPage() {
  // Токен переживает удаление fragment и повторные попытки; НЕ в storage.
  const invitationTokenRef = useRef<string | null>(null);
  const returnPathRef = useRef<string | null>(null);
  const retryCallbackRef = useRef(false);
  const startedRef = useRef(false);
  const startingRef = useRef(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [requestId, setRequestId] = useState<string | null>(null);

  const attempt = useCallback(async () => {
    if (startingRef.current) {
      return;
    }
    startingRef.current = true;
    setPhase("starting");
    setMessage(null);
    setRequestId(null);
    try {
      await fetchCsrf();
      const { authorization_url } = await startTelegramLogin(
        invitationTokenRef.current,
        returnPathRef.current,
        retryCallbackRef.current,
      );
      // OIDC-flow начинается на бэкенде и завершается редиректом в /cms/ (§3):
      // нужен переход верхнего уровня, а не SPA-навигация.
      window.location.assign(authorization_url);
    } catch (error) {
      setMessage(describeAuthError(error));
      setPhase("error");
    } finally {
      startingRef.current = false;
    }
  }, []);

  useEffect(() => {
    const acceptInvitationFromHash = () => {
      const token = parseInvitationToken(window.location.hash);
      if (!token || startingRef.current) {
        return;
      }
      invitationTokenRef.current = token;
      retryCallbackRef.current = false;
      window.history.replaceState(
        window.history.state,
        "",
        stripFragment(window.location.href),
      );
      void attempt();
    };

    // StrictMode вызывает эффект дважды в dev; ref гарантирует один start и
    // сохраняет приглашение между вызовами.
    if (!startedRef.current) {
      startedRef.current = true;
      const url = new URL(window.location.href);
      invitationTokenRef.current = parseInvitationToken(url.hash);
      returnPathRef.current = url.searchParams.get("next");
      const status = url.searchParams.get("auth_error");
      const problemType = url.searchParams.get("auth_problem");
      const requestId = url.searchParams.get("request_id");
      url.searchParams.delete("auth_error");
      url.searchParams.delete("auth_problem");
      url.searchParams.delete("request_id");
      window.history.replaceState(
        window.history.state,
        "",
        stripFragment(url.href),
      );
      if (status !== null) {
        retryCallbackRef.current = true;
        setMessage(authStatusToMessage(Number(status), problemType));
        if (requestId && /^[a-f0-9-]{36}$/i.test(requestId)) {
          setRequestId(requestId);
        }
        setPhase("error");
      } else if (invitationTokenRef.current) {
        void attempt();
      }
    }
    window.addEventListener("hashchange", acceptInvitationFromHash);
    return () =>
      window.removeEventListener("hashchange", acceptInvitationFromHash);
  }, [attempt]);

  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-4 py-10">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="text-xl">Вход в редакцию</CardTitle>
          <CardDescription>
            Вход выполняется через Telegram. Приглашение из ссылки будет
            применено автоматически.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {phase === "starting" ? (
            <output className="text-sm text-muted-foreground">
              Перенаправляем в Telegram…
            </output>
          ) : (
            <div className="space-y-4">
              {phase === "error" && (
                <p className="text-sm text-foreground" role="alert">
                  {message}
                  {requestId && (
                    <small className="block">Запрос {requestId}</small>
                  )}
                </p>
              )}
              <Button type="button" onClick={() => void attempt()}>
                {phase === "error" ? "Повторить" : "Войти через Telegram"}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </main>
  );
}
