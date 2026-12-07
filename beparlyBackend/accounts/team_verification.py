import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.utils.module_loading import import_string
from django.views.decorators.csrf import csrf_exempt

from audit.models import AuditEvent

from .models import AuthSession, Business, BusinessMember, TeamRole, TeamVerification, User, normalize_phone
from .team_policy import TEAM_INVITE, TEAM_PHONE, allows, can_delegate_role, can_manage_employee
from .views import body, current_member, current_session, error


CODE_LIFETIMES = {
    TeamVerification.INVITE: timedelta(hours=24),
    TeamVerification.PHONE: timedelta(minutes=30),
}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def parse_object(request):
    data = body(request)
    if not isinstance(data, dict):
        raise ValueError('Send an object.')
    return data


def audit(challenge, action, actor, entity_id):
    AuditEvent.objects.create(
        business_id=challenge.business_id, actor=actor, entity_type='business_member',
        entity_id=str(entity_id), action=action,
    )


@csrf_exempt
def request_verification(request, business_id, user_id=None):
    if request.method == 'GET' and user_id is None:
        session = current_session(request)
        if not session:
            return error('unauthorized', 'Please sign in.', 401)
        member = current_member(session, business_id)
        if not member or not allows(member, TEAM_INVITE):
            return error('forbidden', 'Your role cannot view invitations.', 403)
        rows = TeamVerification.objects.filter(
            business_id=business_id, purpose=TeamVerification.INVITE,
        ).select_related('team_role').order_by('-expires_at')
        if member.role != BusinessMember.OWNER:
            rows = rows.filter(requested_by=session.user)
        now = timezone.now()
        return JsonResponse({'invitations': [
            {'id': row.pk, 'phone': row.phone, 'role': row.team_role.name,
             'expires_at': row.expires_at.isoformat(),
             'status': 'closed' if row.consumed_at else 'expired' if row.expires_at <= now else 'pending'}
            for row in rows[:50]
        ]})
    if request.method != 'POST':
        return error('method_not_allowed', 'Use POST.', 405)
    session = current_session(request)
    if not session:
        return error('unauthorized', 'Please sign in.', 401)
    purpose = TeamVerification.PHONE if user_id is not None else TeamVerification.INVITE
    grant = TEAM_PHONE if user_id is not None else TEAM_INVITE
    try:
        with transaction.atomic():
            actor = current_member(session, business_id)
            if not actor or not allows(actor, grant):
                return error('forbidden', 'Your role cannot start this request.', 403)
            Business.objects.select_for_update().get(pk=business_id)
            actor = current_member(session, business_id)
            if not actor or not allows(actor, grant):
                return error('forbidden', 'Your role cannot start this request.', 403)
            data = parse_object(request)
            phone = normalize_phone(data.get('phone', ''))
            target, role = None, None
            if purpose == TeamVerification.INVITE:
                if type(data.get('role_id')) is not int:
                    return error('invalid_input', 'Choose an employee role.')
                role = TeamRole.objects.filter(pk=data['role_id'], business_id=business_id).first()
                if not can_delegate_role(actor, role) or role.preserves_legacy_access:
                    return error('forbidden', 'This role is outside your authority.', 403)
                if BusinessMember.objects.filter(business_id=business_id, user__phone=phone).exists():
                    return error('already_member', 'This person already has a membership.', 409)
            else:
                target = BusinessMember.objects.filter(business_id=business_id, user_id=user_id).first()
                if not target or not can_manage_employee(actor, target):
                    return error('forbidden', 'This employee is outside your authority.', 403)
                if User.objects.filter(phone=phone).exists():
                    return error('phone_unavailable', 'This phone number is already in use.', 409)
            sender_path = getattr(settings, 'TEAM_SMS_SENDER', '')
            now = timezone.now()
            lifetime = CODE_LIFETIMES[purpose]
            recent_after = now - timedelta(minutes=1)
            if TeamVerification.objects.filter(
                Q(purpose=TeamVerification.INVITE, expires_at__gt=recent_after + CODE_LIFETIMES[TeamVerification.INVITE])
                | Q(purpose=TeamVerification.PHONE, expires_at__gt=recent_after + CODE_LIFETIMES[TeamVerification.PHONE]),
                requested_by=session.user,
            ).count() >= 5:
                return error('rate_limited', 'Wait a minute before requesting another code.', 429)
            pending = TeamVerification.objects.filter(business_id=business_id, purpose=purpose, phone=phone)
            if pending.filter(expires_at__gt=recent_after + lifetime).exists():
                return error('rate_limited', 'Wait a minute before requesting another code.', 429)
            pending.filter(consumed_at__isnull=True, expires_at__gt=now).update(consumed_at=now)
            if target:
                TeamVerification.objects.filter(
                    purpose=purpose, target_user_id=user_id, consumed_at__isnull=True,
                ).update(consumed_at=now)
            token = secrets.token_urlsafe(24)
            challenge = TeamVerification.objects.create(
                purpose=purpose, business_id=business_id, requested_by=session.user, phone=phone,
                target_user_id=user_id, team_role=role, role_revision=role.revision if role else None,
                token_hash=digest(token), expires_at=now + lifetime,
            )
            if sender_path:
                try:
                    import_string(sender_path)(phone, f'Beparly {purpose} verification code: {token}')
                except Exception:
                    transaction.set_rollback(True)
                    return error('sms_unavailable', 'Could not send the verification code.', 503)
            audit(challenge, f'{purpose}_requested', session.user, target.pk if target else challenge.pk)
    except (ValueError, ValidationError) as exc:
        return error('invalid_input', str(exc))
    result = {'expires_at': challenge.expires_at.isoformat(), 'delivery': 'sms' if sender_path else 'manual'}
    if not sender_path:
        result['code'] = token
    response = JsonResponse(result, status=201)
    response['Cache-Control'] = 'no-store'
    return response


@csrf_exempt
def confirm_verification(request):
    if request.method != 'POST':
        return error('method_not_allowed', 'Use POST.', 405)
    try:
        data = parse_object(request)
        token = data.get('code')
        if not isinstance(token, str) or len(token) != 32:
            return error('invalid_code', 'Enter the verification code.')
        key = digest(token)
        business_id = TeamVerification.objects.filter(token_hash=key).values_list('business_id', flat=True).first()
        if not business_id:
            return error('invalid_code', 'The verification code is invalid or expired.')
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=business_id)
            challenge = TeamVerification.objects.select_for_update().filter(
                token_hash=key, consumed_at__isnull=True, expires_at__gt=timezone.now(),
            ).first()
            if not challenge:
                return error('invalid_code', 'The verification code is invalid or expired.')
            requester = BusinessMember.objects.filter(
                business_id=business_id, user_id=challenge.requested_by_id,
                user__is_active=True, is_active=True,
            ).first()
            session = current_session(request)
            if challenge.purpose == TeamVerification.PHONE:
                if not session or session.user_id != challenge.target_user_id:
                    return error('forbidden', 'Sign in to the employee account to confirm the change.', 403)
                target = current_member(session, business_id)
                if not requester or not target or not allows(requester, TEAM_PHONE) or not can_manage_employee(requester, target):
                    return error('forbidden', 'This phone change is no longer authorized.', 403)
                user = User.objects.select_for_update().get(pk=session.user_id)
                password = data.get('password')
                if not isinstance(password, str) or not user.check_password(password):
                    return error('forbidden', 'Enter your current password.', 403)
                if User.objects.filter(phone=challenge.phone).exists():
                    return error('phone_unavailable', 'This phone number is already in use.', 409)
                user.phone = challenge.phone
                user.save(update_fields=['phone'])
                AuthSession.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())
                audited_id = target.pk
            else:
                role = challenge.team_role
                if not requester or not allows(requester, TEAM_INVITE) or not can_delegate_role(requester, role) or role.revision != challenge.role_revision:
                    return error('forbidden', 'This invitation is no longer authorized.', 403)
                user = User.objects.filter(phone=challenge.phone).first()
                if user:
                    if not session or session.user_id != user.pk:
                        return error('forbidden', 'Sign in with the invited number to accept.', 403)
                else:
                    password = data.get('password')
                    if not isinstance(password, str) or not password or len(password) > 128:
                        return error('invalid_input', 'Choose a password.')
                    validate_password(password, User(phone=challenge.phone))
                    user = User.objects.create_user(challenge.phone, password)
                if BusinessMember.objects.filter(business_id=business_id, user=user).exists():
                    return error('already_member', 'This person already has a membership.', 409)
                membership = BusinessMember.objects.create(
                    business_id=business_id, user=user, role=BusinessMember.EMPLOYEE, team_role=role,
                    can_manage_locations=False, can_post_stock=False, can_manage_purchases=False,
                )
                audited_id = membership.pk
            challenge.consumed_at = timezone.now()
            challenge.save(update_fields=['consumed_at'])
            audit(challenge, f'{challenge.purpose}_confirmed', user, audited_id)
            return JsonResponse({'purpose': challenge.purpose, 'business_id': business_id})
    except IntegrityError:
        return error('conflict', 'The verification conflicts with a recent change.', 409)
    except (ValueError, ValidationError) as exc:
        return error('invalid_input', str(exc))
