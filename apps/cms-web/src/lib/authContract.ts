/**
 * Чистые функции HTTP-контракта аутентификации (§5, §6).
 * Не зависят от DOM, fetch и компонентов — покрываются тестами в node.
 */

const INVITE_PARAM_KEYS = ["invite", "invitation_token"] as const;

const GENERIC_AUTH_ERROR = "Не удалось начать вход. Попробуйте ещё раз.";

/**
 * Достаёт приглашение из URL fragment. Поддерживает `#invite=...` и
 * `#invitation_token=...`; приоритет у `invite`. Пустое значение не считается
 * токеном.
 */
export function parseInvitationToken(hash: string): string | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  const params = new URLSearchParams(raw);
  for (const key of INVITE_PARAM_KEYS) {
    const value = params.get(key);
    if (value !== null && value.trim() !== "") {
      return value.trim();
    }
  }
  return null;
}

/** Убирает fragment из адреса, сохраняя origin, path и query. */
export function stripFragment(href: string): string {
  const hashIndex = href.indexOf("#");
  return hashIndex === -1 ? href : href.slice(0, hashIndex);
}

/** Читает Django CSRF-токен из строки `document.cookie`. */
export function readCsrfToken(cookie: string): string | null {
  for (const part of cookie.split(";")) {
    const trimmed = part.trim();
    const separator = trimmed.indexOf("=");
    if (separator === -1 || trimmed.slice(0, separator) !== "csrftoken") {
      continue;
    }
    const value = trimmed.slice(separator + 1);
    if (value === "") {
      return null;
    }
    try {
      return decodeURIComponent(value);
    } catch {
      return value;
    }
  }
  return null;
}

/** Маппинг `ProblemDetails.status` → человекочитаемое сообщение (§6, Q4). */
export function authStatusToMessage(
  status: number,
  problemType?: string | null,
): string {
  switch (status) {
    case 401:
      return "Не удалось подтвердить вход через Telegram";
    case 410:
      return "Приглашение недействительно";
    case 503:
      return problemType === "urn:cms:error:throttle-unavailable"
        ? "Вход временно недоступен. Попробуйте позже."
        : "Telegram временно недоступен";
    case 403:
      return "Доступ запрещён";
    default:
      return GENERIC_AUTH_ERROR;
  }
}

interface AuthErrorLike {
  status?: unknown;
  problem?: { status?: unknown; type?: unknown } | null;
}

/**
 * Достаёт статус из ошибки API без импорта `AuthApiError` (нет циклов).
 * `ProblemDetails.status` приоритетнее HTTP-статуса ответа.
 */
export function getAuthErrorStatus(error: unknown): number | null {
  if (typeof error !== "object" || error === null) {
    return null;
  }
  const candidate = error as AuthErrorLike;
  if (typeof candidate.problem?.status === "number") {
    return candidate.problem.status;
  }
  if (typeof candidate.status === "number") {
    return candidate.status;
  }
  return null;
}

/** UX-сообщение по статусу и типу, без `detail`/`instance`. */
export function describeAuthError(error: unknown): string {
  const status = getAuthErrorStatus(error);
  if (status === null) return GENERIC_AUTH_ERROR;
  const type = (error as AuthErrorLike).problem?.type;
  return authStatusToMessage(status, typeof type === "string" ? type : null);
}

/** Тело `POST telegram/start/`: токен передаётся только при наличии. */
export function buildTelegramStartBody(
  invitationToken: string | null,
  returnPath: string | null = null,
  retry = false,
): string {
  const body: Record<string, string | boolean> = {};
  if (invitationToken !== null) {
    body.invitation_token = invitationToken;
  }
  if (returnPath !== null) {
    body.next = returnPath;
  }
  if (retry) {
    body.retry = true;
  }
  return JSON.stringify(body);
}
