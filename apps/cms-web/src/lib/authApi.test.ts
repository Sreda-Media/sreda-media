import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  AuthApiError,
  createInvitation,
  fetchCsrf,
  getMe,
  logout,
  startTelegramLogin,
} from "@/lib/authApi";
import { describeAuthError } from "@/lib/authContract";

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("document", { cookie: "csrftoken=csrf-123" });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function firstCall(): { url: string; init: RequestInit } {
  const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
  return { url, init };
}

function headersOf(init: RequestInit): Record<string, string> {
  return (init.headers ?? {}) as Record<string, string>;
}

describe("fetchCsrf", () => {
  it("делает анонимный GET и принимает 204", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(fetchCsrf()).resolves.toBeUndefined();

    const { url, init } = firstCall();
    expect(url).toBe("/api/v1/auth/csrf/");
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("same-origin");
    expect(init.body).toBeUndefined();
  });
});

describe("startTelegramLogin", () => {
  it("POST с CSRF из cookie, JSON и токеном приглашения в теле", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ authorization_url: "https://tg/authorize" }),
        {
          status: 200,
          headers: { "content-type": "application/json" },
        },
      ),
    );

    const result = await startTelegramLogin("invite-256bit");

    expect(result).toEqual({ authorization_url: "https://tg/authorize" });
    const { url, init } = firstCall();
    expect(url).toBe("/api/v1/auth/telegram/start/");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(headersOf(init)["Content-Type"]).toBe("application/json");
    expect(headersOf(init)["X-CSRFToken"]).toBe("csrf-123");
    expect(JSON.parse(init.body as string)).toEqual({
      invitation_token: "invite-256bit",
    });
  });

  it("обычный вход не передаёт токен приглашения", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ authorization_url: "https://tg/authorize" }),
        {
          status: 200,
        },
      ),
    );

    await startTelegramLogin(null);

    const { init } = firstCall();
    expect(JSON.parse(init.body as string)).toEqual({});
  });

  it("без CSRF-cookie не подставляет пустой заголовок", async () => {
    vi.stubGlobal("document", { cookie: "theme=dark" });
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({ authorization_url: "https://tg/authorize" }),
        {
          status: 200,
        },
      ),
    );

    await startTelegramLogin(null);

    expect(headersOf(firstCall().init)["X-CSRFToken"]).toBeUndefined();
  });
});

describe("getMe / logout / createInvitation", () => {
  it("getMe возвращает типизированный профиль", async () => {
    const me = {
      uid: "uuid-1",
      name: "Аня",
      role: "author",
      is_active: true,
    };
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify(me), { status: 200 }),
    );

    await expect(getMe()).resolves.toEqual(me);
    expect(firstCall().url).toBe("/api/v1/auth/me/");
  });

  it("logout делает CSRF-защищённый POST и принимает 204", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(logout()).resolves.toBeUndefined();

    const { url, init } = firstCall();
    expect(url).toBe("/api/v1/auth/logout/");
    expect(init.method).toBe("POST");
    expect(headersOf(init)["X-CSRFToken"]).toBe("csrf-123");
    expect(headersOf(init)["Content-Type"]).toBe("application/json");
  });

  it("createInvitation передаёт роль и срок, возвращает invite_url", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ invite_url: "https://cms/#invite=raw" }), {
        status: 201,
      }),
    );

    await expect(
      createInvitation({ role: "editor", ttl_seconds: 86400 }),
    ).resolves.toEqual({ invite_url: "https://cms/#invite=raw" });

    const { url, init } = firstCall();
    expect(url).toBe("/api/v1/auth/invitations/");
    expect(JSON.parse(init.body as string)).toEqual({
      role: "editor",
      ttl_seconds: 86400,
    });
    expect(headersOf(init)["X-CSRFToken"]).toBe("csrf-123");
  });
});

describe("ошибки", () => {
  function problemResponse(status: number, detail: string): Response {
    return new Response(
      JSON.stringify({
        type: "about:blank",
        title: "Ошибка",
        status,
        detail,
        request_id: "req-1",
        instance: "urn:uuid:req-1",
      }),
      {
        status,
        headers: { "content-type": "application/problem+json" },
      },
    );
  }

  it("парсит application/problem+json в AuthApiError", async () => {
    fetchMock.mockResolvedValue(problemResponse(403, "запрещено"));

    await expect(startTelegramLogin(null)).rejects.toMatchObject({
      name: "AuthApiError",
      status: 403,
      problem: {
        status: 403,
        title: "Ошибка",
        request_id: "req-1",
        instance: "urn:uuid:req-1",
      },
    });
  });

  it("для problem маппинг UX идёт по ProblemDetails.status", async () => {
    fetchMock.mockResolvedValue(problemResponse(410, "истекло"));

    try {
      await startTelegramLogin(null);
      expect.unreachable("ожидалась ошибка");
    } catch (error) {
      expect(error).toBeInstanceOf(AuthApiError);
      expect(describeAuthError(error)).toBe("Приглашение недействительно");
    }
  });

  it("сообщение ошибки не раскрывает detail problem", async () => {
    fetchMock.mockResolvedValue(
      problemResponse(410, "invite=SUPER_SECRET_RAW_TOKEN"),
    );

    try {
      await startTelegramLogin(null);
      expect.unreachable("ожидалась ошибка");
    } catch (error) {
      expect((error as Error).message).not.toContain("SUPER_SECRET_RAW_TOKEN");
    }
  });

  it("без problem+json оставляет problem = null", async () => {
    fetchMock.mockResolvedValue(
      new Response("server error", {
        status: 500,
        headers: { "content-type": "text/plain" },
      }),
    );

    await expect(getMe()).rejects.toMatchObject({
      name: "AuthApiError",
      status: 500,
      problem: null,
    });
  });

  it("не пишет чувствительные данные в консоль", async () => {
    const log = vi.spyOn(console, "log").mockImplementation(() => undefined);
    const error = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    fetchMock.mockResolvedValue(
      problemResponse(503, "authorization_url=https://tg/secret&state=abc"),
    );

    await expect(startTelegramLogin("invite-raw")).rejects.toBeInstanceOf(
      AuthApiError,
    );

    expect(log).not.toHaveBeenCalled();
    expect(error).not.toHaveBeenCalled();
  });
});
