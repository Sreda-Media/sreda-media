import { describe, expect, it } from "vitest";

import {
  authStatusToMessage,
  buildTelegramStartBody,
  describeAuthError,
  getAuthErrorStatus,
  parseInvitationToken,
  readCsrfToken,
  stripFragment,
} from "@/lib/authContract";

describe("parseInvitationToken", () => {
  it("читает ключ invite из fragment", () => {
    expect(parseInvitationToken("#invite=abc123")).toBe("abc123");
  });

  it("поддерживает ключ invitation_token", () => {
    expect(parseInvitationToken("#invitation_token=xyz789")).toBe("xyz789");
  });

  it("отдаёт приоритет invite при обоих ключах", () => {
    expect(parseInvitationToken("#invite=first&invitation_token=second")).toBe(
      "first",
    );
  });

  it("работает без ведущей решётки и с URL-кодированием", () => {
    expect(parseInvitationToken("invite=a%2Bb%3Dc")).toBe("a+b=c");
  });

  it("сохраняет query-подобные фрагменты с лишними параметрами", () => {
    expect(parseInvitationToken("#foo=1&invite=tok&bar=2")).toBe("tok");
  });

  it("возвращает null для пустого, пробельного или отсутствующего токена", () => {
    expect(parseInvitationToken("")).toBeNull();
    expect(parseInvitationToken("#")).toBeNull();
    expect(parseInvitationToken("#invite=")).toBeNull();
    expect(parseInvitationToken("#invite=%20%20")).toBeNull();
    expect(parseInvitationToken("#other=1")).toBeNull();
  });
});

describe("stripFragment", () => {
  it("убирает fragment, сохраняя path и query", () => {
    expect(stripFragment("https://sreda.sielom.ru/cms/login#invite=tok")).toBe(
      "https://sreda.sielom.ru/cms/login",
    );
    expect(stripFragment("/cms/login?from=/candidates#invite=tok")).toBe(
      "/cms/login?from=/candidates",
    );
  });

  it("не меняет адрес без fragment", () => {
    expect(stripFragment("https://sreda.sielom.ru/cms/login")).toBe(
      "https://sreda.sielom.ru/cms/login",
    );
  });

  it("убирает пустой fragment", () => {
    expect(stripFragment("https://sreda.sielom.ru/cms/login#")).toBe(
      "https://sreda.sielom.ru/cms/login",
    );
  });
});

describe("readCsrfToken", () => {
  it("достаёт csrftoken среди других cookie", () => {
    expect(readCsrfToken("sessionid=s; csrftoken=abc123; theme=dark")).toBe(
      "abc123",
    );
  });

  it("декодирует URL-кодированное значение", () => {
    expect(readCsrfToken("csrftoken=a%2Bb%3Dc")).toBe("a+b=c");
  });

  it("возвращает null, если cookie нет или значение пустое", () => {
    expect(readCsrfToken("")).toBeNull();
    expect(readCsrfToken("sessionid=s; theme=dark")).toBeNull();
    expect(readCsrfToken("csrftoken=")).toBeNull();
  });

  it("не путает csrftoken с похожими именами", () => {
    expect(readCsrfToken("xcsrftoken=wrong; csrftoken=right")).toBe("right");
    expect(readCsrfToken("xcsrftoken=only")).toBeNull();
  });
});

describe("authStatusToMessage", () => {
  it("distinguishes a throttle outage from a Telegram outage", () => {
    const type = "urn:cms:error:throttle-unavailable";
    const message = "Вход временно недоступен. Попробуйте позже.";
    expect(authStatusToMessage(503, type)).toBe(message);
    expect(describeAuthError({ problem: { status: 503, type } })).toBe(message);
  });

  it.each([
    [401, "Не удалось подтвердить вход через Telegram"],
    [410, "Приглашение недействительно"],
    [503, "Telegram временно недоступен"],
    [403, "Доступ запрещён"],
  ] as const)("маппит статус %i в «%s»", (status, expected) => {
    expect(authStatusToMessage(status)).toBe(expected);
  });

  it("для прочих статусов даёт общее сообщение", () => {
    const generic = "Не удалось начать вход. Попробуйте ещё раз.";
    expect(authStatusToMessage(400)).toBe(generic);
    expect(authStatusToMessage(500)).toBe(generic);
  });
});

describe("getAuthErrorStatus / describeAuthError", () => {
  it("берёт ProblemDetails.status приоритетнее HTTP-статуса", () => {
    expect(getAuthErrorStatus({ status: 500, problem: { status: 410 } })).toBe(
      410,
    );
  });

  it("падает обратно на HTTP-статус без problem", () => {
    expect(getAuthErrorStatus({ status: 403, problem: null })).toBe(403);
  });

  it("описание ошибки использует только статус", () => {
    expect(describeAuthError({ status: 410, problem: { status: 410 } })).toBe(
      "Приглашение недействительно",
    );
    expect(describeAuthError({ status: 503 })).toBe(
      "Telegram временно недоступен",
    );
  });

  it("сетевая ошибка без статуса даёт общее сообщение", () => {
    expect(getAuthErrorStatus(new TypeError("fetch failed"))).toBeNull();
    expect(describeAuthError(new Error("boom"))).toBe(
      "Не удалось начать вход. Попробуйте ещё раз.",
    );
  });
});

describe("buildTelegramStartBody", () => {
  it("requests a server-side retry without resending the invitation token", () => {
    expect(JSON.parse(buildTelegramStartBody(null, null, true))).toEqual({
      retry: true,
    });
  });

  it("без приглашения шлёт пустой JSON-объект", () => {
    expect(buildTelegramStartBody(null)).toBe("{}");
    expect(JSON.parse(buildTelegramStartBody(null))).toEqual({});
  });

  it("с приглашением кладёт только invitation_token", () => {
    const body = buildTelegramStartBody("tok-256bit");
    expect(JSON.parse(body)).toEqual({ invitation_token: "tok-256bit" });
  });

  it("не добавляет токен в обычный вход и не сериализует лишние поля", () => {
    const body = JSON.parse(buildTelegramStartBody(null)) as Record<
      string,
      unknown
    >;
    expect(Object.keys(body)).toEqual([]);
  });
});
