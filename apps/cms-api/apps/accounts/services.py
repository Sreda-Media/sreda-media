"""Application services accounts (ADR 0011 § 2): use cases, права, транзакции."""

from datetime import timedelta
from typing import Any
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID, uuid4

from asgiref.sync import sync_to_async
from django.contrib.sessions.models import Session as DbSession
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from structlog.contextvars import get_contextvars

from apps.accounts.crypto import (
    digest_invite_token,
    generate_invite_token,
    generate_nonce,
    generate_pkce,
    generate_state,
)
from apps.accounts.exceptions import (
    AccountDeactivatedError,
    IdentityConflictError,
    InvalidAuthFlowError,
    InvitationGoneError,
    InvitationRequiredError,
    ProviderDeniedError,
    RoleAssignmentForbiddenError,
)
from apps.accounts.models import AuditEvent, Invitation, ProviderIdentity
from apps.accounts.policy import STAFF_ROLES, can_issue_invitation, can_manage_accounts
from apps.accounts.ports import Clock, TelegramOidcPort, VerifiedIdentity
from apps.accounts.schemas import TelegramCallbackQuerySchema
from apps.users.exceptions import UserNotFoundError
from apps.users.models import CustomUser
from config.runtime import AppSettings

FLOW_SESSION_KEY = "cms.auth.telegram_flow"
RETRY_SESSION_KEY = "cms.auth.telegram_retry"
_PROVIDER = ProviderIdentity.Provider.TELEGRAM


def admin_return_path(value: str) -> str | None:
    """Разрешить только относительный адрес внутри Django admin."""
    if not value.startswith("/admin/") or not url_has_allowed_host_and_scheme(value, allowed_hosts=set()):
        return None
    path = unquote(urlsplit(value).path)
    if "\\" in path or any(segment in {".", ".."} for segment in path.split("/")):
        return None
    return value


def _store_flow(session: Any, flow: dict[str, Any]) -> None:
    """Записать попытку в DB-сессии (вызывается внутри sync_to_async)."""
    session.pop(RETRY_SESSION_KEY, None)
    session[FLOW_SESSION_KEY] = flow
    session.modified = True


def _take_flow_once(
    session: Any,
    query: TelegramCallbackQuerySchema,
    auth_flow_ttl: int,
    clock: Clock,
) -> dict[str, Any]:
    """Атомарно забрать попытку по совпадающему state и сроку до обмена.

    Блокируем строку DB-сессии: два параллельных callback не могут
    прочитать одну попытку. Несовпадающий state не удаляет flow, поэтому
    устаревший callback из другой вкладки не гасит текущую попытку.
    После commit сетевая часть идёт вне бизнес-транзакции.
    """
    session_key = session.session_key
    if not session_key:
        raise InvalidAuthFlowError
    with transaction.atomic():
        row = (
            DbSession.objects.select_for_update()
            .filter(session_key=session_key, expire_date__gt=timezone.now())
            .first()
        )
        if row is None:
            raise InvalidAuthFlowError
        data = row.get_decoded()
        flow = data.get(FLOW_SESSION_KEY)
        if not isinstance(flow, dict):
            raise InvalidAuthFlowError
        if flow.get("created_at", 0) + auth_flow_ttl < clock.timestamp():
            raise InvalidAuthFlowError
        if not query.state or query.state != flow.get("state"):
            raise InvalidAuthFlowError
        if not query.code and not query.error:
            raise InvalidAuthFlowError
        del data[FLOW_SESSION_KEY]
        data[RETRY_SESSION_KEY] = {
            "invitation_id": flow.get("invitation_id"),
            "return_path": flow.get("return_path"),
            "created_at": flow["created_at"],
        }
        row.session_data = session.encode(data)
        row.save(update_fields=["session_data"])
        session.clear()
        session.update(data)
        session.modified = False
    return flow


def _current_request_id() -> UUID | None:
    """Correlation ID запроса из structlog contextvars (ADR 0005), без private payload."""
    raw = get_contextvars().get("request_id")
    if not isinstance(raw, str):
        return None
    try:
        return UUID(raw)
    except ValueError:
        return None


def record_auth_failure(category: AuditEvent.Category) -> None:
    """Записать отказ входа или запрет критичного действия после отката."""
    _audit(category)


def _audit(
    category: AuditEvent.Category,
    *,
    actor: CustomUser | None = None,
    subject_user: CustomUser | None = None,
    invitation: Invitation | None = None,
) -> None:
    """Записать закрытое событие без private payload (ADR 0009 § 6)."""
    AuditEvent.objects.create(
        category=category,
        actor=actor,
        subject_user=subject_user,
        invitation=invitation,
        request_id=_current_request_id(),
    )


def _placeholder_username() -> str:
    """Локальный username CMS без provider-данных (ADR 0009 § 1).

    Telegram-идентичность живёт только в ``ProviderIdentity``. ``username`` —
    legacy-поле Django, не ключ входа, поэтому не должен содержать ни числовой
    Telegram ID, ни ник из provider.
    """
    return f"staff-{uuid4().hex}"


class InvitationService:
    """Выдача и отзыв одноразовых приглашений (спека § 2)."""

    def __init__(self, settings: AppSettings, clock: Clock) -> None:
        self._settings = settings
        self._clock = clock

    def issue(self, actor: CustomUser, role: str, ttl_seconds: int | None = None) -> str:
        """Создать приглашение и вернуть invite_url с токеном во fragment."""
        if not can_issue_invitation(actor, role):
            raise RoleAssignmentForbiddenError
        raw_token = generate_invite_token()
        ttl = ttl_seconds or self._settings.invitation_ttl_seconds
        with transaction.atomic():
            invitation = Invitation.objects.create(
                token_digest=digest_invite_token(raw_token),
                role=role,
                issued_by=actor,
                issued_by_system=False,
                expires_at=self._clock.now() + timedelta(seconds=ttl),
            )
            _audit(AuditEvent.Category.INVITE_ISSUED, actor=actor, invitation=invitation)
        return f"{self._settings.cms_public_origin.rstrip('/')}/cms/login#invite={quote(raw_token, safe='')}"

    def issue_system_invitation(self, role: str, ttl_seconds: int | None = None) -> str:
        """Первичный доступ администратора: операция развёртывания (Q6)."""
        if role not in STAFF_ROLES:
            raise RoleAssignmentForbiddenError
        raw_token = generate_invite_token()
        ttl = ttl_seconds or self._settings.invitation_ttl_seconds
        with transaction.atomic():
            invitation = Invitation.objects.create(
                token_digest=digest_invite_token(raw_token),
                role=role,
                issued_by=None,
                issued_by_system=True,
                expires_at=self._clock.now() + timedelta(seconds=ttl),
            )
            _audit(AuditEvent.Category.INVITE_ISSUED, invitation=invitation)
        return f"{self._settings.cms_public_origin.rstrip('/')}/cms/login#invite={quote(raw_token, safe='')}"

    def revoke(self, actor: CustomUser, invitation_id: int) -> None:
        """Отозвать приглашение; после start проверка повторяется в финальной транзакции."""
        if not can_manage_accounts(actor):
            raise RoleAssignmentForbiddenError
        with transaction.atomic():
            invitation = Invitation.objects.select_for_update().get(pk=invitation_id)
            if invitation.consumed_at is not None or invitation.revoked_at is not None:
                raise InvitationGoneError
            invitation.revoked_at = self._clock.now()
            invitation.save(update_fields=["revoked_at"])
            _audit(AuditEvent.Category.INVITE_REVOKED, actor=actor, invitation=invitation)


class LoginService:
    """Серверный OIDC-flow: begin → callback → атомарная финализация (спека § 3)."""

    def __init__(self, oidc: TelegramOidcPort, settings: AppSettings, clock: Clock) -> None:
        self._oidc = oidc
        self._settings = settings
        self._clock = clock

    async def begin(
        self, session: Any, invitation_token: str | None, return_path: str | None = None, *, retry: bool = False
    ) -> str:
        """Создать короткоживущую попытку в сессии браузера и вернуть URL Telegram."""
        invitation_id: int | None = None
        if invitation_token:
            invitation = await Invitation.objects.filter(token_digest=digest_invite_token(invitation_token)).afirst()
            if invitation is None:
                raise InvitationGoneError
            _ensure_invitation_valid(invitation, self._clock.now())
            invitation_id = invitation.pk
        elif retry:
            previous = await sync_to_async(session.get, thread_sensitive=True)(RETRY_SESSION_KEY)
            if previous is not None:
                invitation_id = previous["invitation_id"]
                if invitation_id is not None:
                    if previous["created_at"] + self._settings.auth_flow_ttl_seconds < self._clock.timestamp():
                        raise InvitationGoneError
                    invitation = await Invitation.objects.filter(pk=invitation_id).afirst()
                    _ensure_invitation_valid(invitation, self._clock.now())
                return_path = return_path or previous["return_path"]

        verifier, challenge = generate_pkce()
        state = generate_state()
        nonce = generate_nonce()
        flow = {
            "state": state,
            "nonce": nonce,
            "code_verifier": verifier,
            "invitation_id": invitation_id,
            "return_path": admin_return_path(return_path) if return_path else None,
            "created_at": self._clock.timestamp(),
        }
        authorization_url = await self._oidc.build_authorization_url(state=state, nonce=nonce, code_challenge=challenge)
        # SessionStore лениво читает БД; в async-контроллере это sync-операция.
        await sync_to_async(_store_flow, thread_sensitive=True)(session, flow)
        return authorization_url

    async def complete(self, session: Any, query: TelegramCallbackQuerySchema) -> tuple[CustomUser, str | None]:
        """Забрать попытку однократно, проверить identity и атомарно финализировать вход."""
        flow = await sync_to_async(_take_flow_once, thread_sensitive=True)(
            session, query, self._settings.auth_flow_ttl_seconds, self._clock
        )

        # Сетевой обмен вне бизнес-транзакции (ADR 0009 § 3).
        if query.error:
            raise ProviderDeniedError
        if not query.code:
            raise InvalidAuthFlowError
        identity = await self._oidc.exchange_code(
            code=query.code,
            code_verifier=str(flow["code_verifier"]),
            nonce=str(flow["nonce"]),
        )
        user = await sync_to_async(self._finalize, thread_sensitive=True)(identity, flow)
        await sync_to_async(session.pop, thread_sensitive=True)(RETRY_SESSION_KEY, None)
        return user, flow.get("return_path") if can_manage_accounts(user) else None

    def _finalize(self, identity: VerifiedIdentity, flow: dict[str, Any]) -> CustomUser:
        """Одна транзакция PostgreSQL: привязка, пользователь, consume, аудит."""
        with transaction.atomic():
            existing = (
                ProviderIdentity.objects.select_related("user")
                .filter(provider=_PROVIDER, subject=identity.subject)
                .first()
            )
            if existing is not None:
                return self._login_existing(existing, identity)
            return self._create_staff(identity, flow)

    def _login_existing(self, existing: ProviderIdentity, identity: VerifiedIdentity) -> CustomUser:
        """Повторный вход: роль не меняется, приглашение не расходуется."""
        if existing.issuer != self._settings.telegram_oidc_issuer or existing.telegram_id != identity.telegram_id:
            raise IdentityConflictError
        user = existing.user
        if not user.is_active:
            raise AccountDeactivatedError
        existing.name = identity.name
        existing.preferred_username = identity.preferred_username
        existing.save(update_fields=["name", "preferred_username"])
        user.first_name = identity.name[:150]
        user.save(update_fields=["first_name"])
        _audit(AuditEvent.Category.LOGIN_SUCCESS, subject_user=user)
        return user

    def _create_staff(self, identity: VerifiedIdentity, flow: dict[str, Any]) -> CustomUser:
        """Новый сотрудник: роль только из приглашения, без автообъединения аккаунтов."""
        if ProviderIdentity.objects.filter(telegram_id=identity.telegram_id).exists():
            raise IdentityConflictError
        invitation_id = flow.get("invitation_id")
        if invitation_id is None:
            raise InvitationRequiredError

        invitation = Invitation.objects.select_for_update().filter(pk=invitation_id).first()
        if invitation is None:
            raise InvitationGoneError
        # Часы читаем СРАЗУ ПОСЛЕ блокировки: ожидание не должно пропустить срок.
        now = self._clock.now()
        _ensure_invitation_valid(invitation, now)
        if invitation.role not in STAFF_ROLES:
            raise RoleAssignmentForbiddenError

        try:
            user = CustomUser.objects.create(
                username=_placeholder_username(),
                first_name=identity.name[:150],
                role=invitation.role,
                is_active=True,
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            ProviderIdentity.objects.create(
                provider=_PROVIDER,
                subject=identity.subject,
                issuer=self._settings.telegram_oidc_issuer,
                telegram_id=identity.telegram_id,
                user=user,
                name=identity.name,
                preferred_username=identity.preferred_username,
            )
        except IntegrityError as exc:
            raise IdentityConflictError from exc

        invitation.consumed_at = now
        invitation.consumed_by = user
        invitation.save(update_fields=["consumed_at", "consumed_by"])
        _audit(AuditEvent.Category.INVITE_CONSUMED, subject_user=user, invitation=invitation)
        _audit(AuditEvent.Category.LOGIN_SUCCESS, subject_user=user)
        return user


def _ensure_invitation_valid(invitation: Invitation | None, now: Any) -> None:
    """Повторная проверка срока/отзыва/расходования; 410 для ранее выданных."""
    if invitation is None:
        raise InvitationGoneError
    if invitation.revoked_at is not None or invitation.consumed_at is not None or invitation.expires_at <= now:
        raise InvitationGoneError


class AccountAdminService:
    """AUTH-04: смена роли и деактивация через один и тот же серверный сценарий."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def update_role(self, actor: CustomUser, user_id: int, new_role: str) -> CustomUser:
        """Сменить роль уполномоченным admin."""
        if not can_manage_accounts(actor):
            raise RoleAssignmentForbiddenError
        if new_role not in STAFF_ROLES:
            raise RoleAssignmentForbiddenError
        with transaction.atomic():
            try:
                user = CustomUser.objects.select_for_update().get(pk=user_id)
            except CustomUser.DoesNotExist:
                raise UserNotFoundError from None
            user.role = new_role
            user.save(update_fields=["role"])
            _audit(AuditEvent.Category.ROLE_CHANGED, actor=actor, subject_user=user)
        return user

    def deactivate(self, actor: CustomUser, user_id: int) -> CustomUser:
        """Деактивировать; старые cookie не дают доступа и на чтение (AC-2)."""
        if not can_manage_accounts(actor):
            raise RoleAssignmentForbiddenError
        with transaction.atomic():
            try:
                user = CustomUser.objects.select_for_update().get(pk=user_id)
            except CustomUser.DoesNotExist:
                raise UserNotFoundError from None
            user.is_active = False
            user.save(update_fields=["is_active"])
            _audit(AuditEvent.Category.ACCOUNT_DEACTIVATED, actor=actor, subject_user=user)
        return user
