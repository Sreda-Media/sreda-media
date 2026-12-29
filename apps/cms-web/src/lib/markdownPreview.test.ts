import {
  negativeFixtures,
  positiveFixtures,
} from "@sreda/remark-directives/fixtures";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  MarkdownContent,
  MarkdownErrorAlert,
} from "@/components/layout/MarkdownContent";
import {
  describeMarkdownError,
  parseMarkdownError,
} from "@/lib/markdownDiagnostics";

function renderMarkdown(markdown: string): string {
  return renderToStaticMarkup(createElement(MarkdownContent, { markdown }));
}

function errorText(error: unknown): string {
  if (typeof error === "object" && error !== null) {
    const candidate = error as { message?: unknown; reason?: unknown };
    const message =
      typeof candidate.message === "string" ? candidate.message : "";
    const reason = typeof candidate.reason === "string" ? candidate.reason : "";
    return `${String(error)} ${message} ${reason}`;
  }
  return String(error);
}

describe("MarkdownContent: позитивные фикстуры", () => {
  for (const fixture of positiveFixtures) {
    it(`рендерит ${fixture.id}`, () => {
      const html = renderMarkdown(fixture.markdown);

      for (const expected of fixture.htmlIncludes) {
        expect(html).toContain(expected);
      }
      for (const excluded of fixture.htmlExcludes ?? []) {
        expect(html).not.toContain(excluded);
      }
    });
  }
});

describe("MarkdownContent: негативные фикстуры", () => {
  for (const fixture of negativeFixtures) {
    it(`отклоняет ${fixture.id}`, () => {
      let thrown: unknown;
      try {
        renderMarkdown(fixture.markdown);
      } catch (error) {
        thrown = error;
      }

      expect(thrown).toBeDefined();
      const text = errorText(thrown);
      expect(text).toContain(fixture.errorIncludes);
      if (fixture.errorFragment !== undefined) {
        expect(text).toContain(fixture.errorFragment);
      }
      if (fixture.errorLine !== undefined) {
        expect(parseMarkdownError(thrown).line).toBe(fixture.errorLine);
      }
    });
  }
});

describe("MarkdownContent: безопасность и переносы строк", () => {
  it("не превращает обычные переносы строк в <br>", () => {
    const html = renderMarkdown("первая строка\nвторая строка");

    expect(html).not.toContain("<br");
    expect(html).toContain("первая строка");
    expect(html).toContain("вторая строка");
  });

  it("показывает диагностику в fallback вместо падения редактора", () => {
    const html = renderToStaticMarkup(
      createElement(MarkdownErrorAlert, {
        error: {
          reason: "HTML в Markdown запрещён: <script>alert(1)</script>",
          line: 2,
          column: 1,
        },
      }),
    );

    expect(html).toContain('role="alert"');
    expect(html).toContain("Не удалось показать предпросмотр");
    expect(html).toContain(
      "Строка 2, колонка 1: HTML в Markdown запрещён: &lt;script&gt;alert(1)&lt;/script&gt;",
    );
    expect(html).not.toContain("<script");
  });
});

describe("markdownDiagnostics", () => {
  it("читает reason, line и column из VFileMessage-подобной ошибки", () => {
    const error = {
      name: "3:1",
      reason: "HTML в Markdown запрещён: <script>",
      message: "3:1-3:8: HTML в Markdown запрещён: <script>",
      line: 3,
      column: 1,
    };

    expect(parseMarkdownError(error)).toEqual({
      message: "HTML в Markdown запрещён: <script>",
      line: 3,
      column: 1,
    });
    expect(describeMarkdownError(error)).toBe(
      "Строка 3, колонка 1: HTML в Markdown запрещён: <script>",
    );
  });

  it("берёт message обычного Error без координат", () => {
    const error = new Error("Неизвестная директива foo");

    expect(parseMarkdownError(error)).toEqual({
      message: "Неизвестная директива foo",
    });
    expect(describeMarkdownError(error)).toBe("Неизвестная директива foo");
  });

  it("форматирует позицию без колонки", () => {
    expect(describeMarkdownError({ reason: "Ошибка", line: 2 })).toBe(
      "Строка 2: Ошибка",
    );
  });

  it("использует String(error) для неизвестных значений", () => {
    expect(parseMarkdownError("boom")).toEqual({ message: "boom" });
    expect(describeMarkdownError("boom")).toBe("boom");
    expect(parseMarkdownError(null)).toEqual({ message: "null" });
  });
});
