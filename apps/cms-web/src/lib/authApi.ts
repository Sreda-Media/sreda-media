import { buildTelegramStartBody, readCsrfToken } from "@/lib/authContract";
import type {
  CmsRole,
  InvitationResponse,
  Me,
  ProblemDetails,
  TelegramStartResponse,
} from "@/types/auth";

export type {
  CmsRole,
  InvitationResponse,
  Me,
  ProblemDetails,
  TelegramStartResponse,
};

/** Префикс контракта §5. Путь от корня origin, а не от basename `/cms/`. */
const AUTH_BASE = "/api/v1/auth";

export interface InvitationDraft {
  readonly role: Exclude<CmsRole, "member">;
  /** Срок действия в секундах; не указан — берётся серверный TTL из конфигурации. */
  readonly ttl_seconds?: number;
}

/**
 * Ошибка HTTP-контракта аутентификации. Текст намеренно общий: `detail`
 * и `instance` problem не утекают в сообщение и логи (§6).
 */
export class AuthApiError extends Error {
  readonly status: number;
  readonly problem: ProblemDetails | null;

  constructor(status: number, problem: ProblemDetails | null) {
    super(`Запрос аутентификации завершился ошибкой (HTTP ${status})`);
    this.name = "AuthApiError";
    this.status = status;
    this.problem = problem;
  }
}

function readCsrfCookie(): string {
  return typeof document === "undefined" ? "" : document.cookie;
}

function getInit(): RequestInit {
  return {
    method: "GET",
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  };
}

function postInit(body = "{}"): RequestInit {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  const token = readCsrfToken(readCsrfCookie());
  if (token !== null) {
    headers["X-CSRFToken"] = token;
  }
  return {
    method: "POST",
    credentials: "same-origin",
    headers,
    body,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function asString(value: unknown, fallback: string): string {
  return typeof value === "string" ? value : fallback;
}

function normalizeProblem(data: unknown, status: number): ProblemDetails {
  const record = isRecord(data) ? data : {};
  return {
    type: asString(record.type, "about:blank"),
    title: asString(record.title, "Ошибка запроса"),
    status: typeof record.status === "number" ? record.status : status,
    detail: asString(record.detail, ""),
    request_id: asString(record.request_id, ""),
    instance: asString(record.instance, ""),
  };
}

async function parseProblem(
  response: Response,
): Promise<ProblemDetails | null> {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.toLowerCase().includes("application/problem+json")) {
    return null;
  }
  try {
    return normalizeProblem(await response.json(), response.status);
  } catch {
    return null;
  }
}

async function assertOk(response: Response): Promise<void> {
  if (!response.ok) {
    throw new AuthApiError(response.status, await parseProblem(response));
  }
}

/** `GET csrf/` (204) — ставит CSRF cookie до первого POST. */
export async function fetchCsrf(): Promise<void> {
  await assertOk(await fetch(`${AUTH_BASE}/csrf/`, getInit()));
}

/** `GET me/` — профиль текущей сессии. */
export async function getMe(): Promise<Me> {
  const response = await fetch(`${AUTH_BASE}/me/`, getInit());
  await assertOk(response);
  return (await response.json()) as Me;
}

/** `POST telegram/start/` — начинает OIDC-flow, отдаёт URL для перехода. */
export async function startTelegramLogin(
  invitationToken: string | null,
  returnPath: string | null = null,
  retry = false,
): Promise<TelegramStartResponse> {
  const response = await fetch(
    `${AUTH_BASE}/telegram/start/`,
    postInit(buildTelegramStartBody(invitationToken, returnPath, retry)),
  );
  await assertOk(response);
  return (await response.json()) as TelegramStartResponse;
}

/** `POST logout/` (204) — очищает сессию. */
export async function logout(): Promise<void> {
  await assertOk(await fetch(`${AUTH_BASE}/logout/`, postInit()));
}

/** `POST invitations/` (201) — выдача приглашения для admin/editor UI. */
export async function createInvitation(
  draft: InvitationDraft,
): Promise<InvitationResponse> {
  const response = await fetch(
    `${AUTH_BASE}/invitations/`,
    postInit(JSON.stringify(draft)),
  );
  await assertOk(response);
  return (await response.json()) as InvitationResponse;
}
