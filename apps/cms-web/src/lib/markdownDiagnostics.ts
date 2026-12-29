/**
 * Диагностика ошибок Markdown-превью (VFileMessage из `file.fail`).
 * Чистые функции без DOM и React — покрываются тестами в node.
 */

export interface MarkdownErrorInfo {
  message: string;
  line?: number;
  column?: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function nonEmptyString(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

/**
 * Достаёт человекочитаемое сообщение и позицию из ошибки.
 * У `VFileMessage` поле `name` — это позиция, а не имя класса, поэтому
 * опираемся на `reason`/`message`/`line`/`column`.
 */
export function parseMarkdownError(error: unknown): MarkdownErrorInfo {
  if (!isRecord(error)) {
    return { message: String(error) };
  }

  const message =
    nonEmptyString(error.reason) ??
    nonEmptyString(error.message) ??
    String(error);
  const result: MarkdownErrorInfo = { message };

  if (typeof error.line === "number" && Number.isFinite(error.line)) {
    result.line = error.line;
  }
  if (typeof error.column === "number" && Number.isFinite(error.column)) {
    result.column = error.column;
  }

  return result;
}

/** Формирует понятное сообщение об ошибке для пользователя CMS. */
export function describeMarkdownError(error: unknown): string {
  const { message, line, column } = parseMarkdownError(error);
  const text = message.trim() || "Неизвестная ошибка Markdown";

  if (line === undefined) {
    return text;
  }

  const position =
    column === undefined
      ? `Строка ${line}`
      : `Строка ${line}, колонка ${column}`;
  return `${position}: ${text}`;
}
