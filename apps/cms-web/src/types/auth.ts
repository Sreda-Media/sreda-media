/** Роли PRD §4. `member` — legacy-роль без CMS-доступа (§4, AC-8). */
export type CmsRole =
  | "author"
  | "trusted_author"
  | "editor"
  | "observer"
  | "admin"
  | "member";

/** Профиль текущего сотрудника (`GET me/`, §5). */
export interface Me {
  readonly uid: string;
  readonly name: string;
  readonly role: CmsRole;
  readonly is_active: boolean;
}

/** `application/problem+json` (ADR 0019, §6). */
export interface ProblemDetails {
  readonly type: string;
  readonly title: string;
  readonly status: number;
  readonly detail: string;
  readonly request_id: string;
  readonly instance: string;
}

export interface InvitationResponse {
  readonly invite_url: string;
}

export interface TelegramStartResponse {
  readonly authorization_url: string;
}
