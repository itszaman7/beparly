"""Admin-approved, single-use password recovery for the account owner."""
import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from .models import AuthSession, PasswordChangeRequest, User, normalize_phone
from .views import body, current_session, error


def limited(request, operation, phone):
    # Bound both distributed attempts against one phone and attempts from one source.
    for scope in (f'phone:{phone}', f'ip:{request.META.get("REMOTE_ADDR", "")}'):
        key = 'password-change:' + hashlib.sha256(f'{operation}:{scope}'.encode()).hexdigest()
        if cache.add(key, 1, timeout=900):
            continue
        try:
            count = cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=900)
            count = 1
        if count > (5 if operation == 'request' else 10):
            return True
    return False


def public_ticket(ticket):
    state = ticket.status
    if state == 'approved' and ticket.expires_at <= timezone.now():
        state = 'expired'
    return {'id': ticket.pk, 'status': state, 'created_at': ticket.created_at.isoformat(),
            'expires_at': ticket.expires_at.isoformat() if ticket.expires_at else None}


@transaction.atomic
def review_ticket(ticket_id, actor, approve):
    if not actor.is_active or not actor.is_staff or not actor.has_perms(
        ['accounts.change_passwordchangerequest', 'accounts.change_user']
    ):
        raise PermissionDenied
    target_id = PasswordChangeRequest.objects.values_list('user_id', flat=True).get(pk=ticket_id)
    user = User.objects.select_for_update().get(pk=target_id)
    ticket = PasswordChangeRequest.objects.select_for_update().get(pk=ticket_id)
    if (user.is_staff or user.is_superuser) and not actor.is_superuser:
        raise PermissionDenied
    now = timezone.now()
    if ticket.status not in ('pending', 'approved'):
        raise ValueError('Only open requests can be reviewed.')
    if approve and ticket.status == 'approved' and ticket.expires_at > now:
        raise ValueError('Already approved. Reject this request before issuing a replacement code.')
    if approve and (not user.is_active or user.phone != ticket.phone):
        raise ValueError('The account is inactive or its phone number changed. Request approval again.')
    code = secrets.token_urlsafe(9) if approve else ''
    ticket.status = 'approved' if approve else 'rejected'
    ticket.reviewed_by = actor
    ticket.reviewed_at = now
    ticket.expires_at = now + timedelta(days=2) if approve else None
    ticket.code_hash = hashlib.sha256(code.encode()).hexdigest() if approve else ''
    ticket.password_snapshot = user.get_session_auth_hash() if approve else ''
    ticket.failed_attempts = 0
    ticket.save()
    return code


@csrf_exempt
@never_cache
def requests(request):
    session = current_session(request)
    if 'Authorization' in request.headers and not session:
        return error('unauthorized', 'Please sign in again.', 401)
    if request.method == 'GET':
        if not session:
            return error('unauthorized', 'Please sign in.', 401)
        ticket = PasswordChangeRequest.objects.filter(user_id=session.user_id).first()
        return JsonResponse({'ticket': public_ticket(ticket) if ticket else None})
    if request.method != 'POST':
        return error('method_not_allowed', 'Use GET or POST.', 405)
    try:
        data = body(request)
        phone = session.user.phone if session else normalize_phone(data.get('phone', ''))
        if session and 'phone' in data and normalize_phone(data['phone']) != phone:
            return error('forbidden', 'Request a password change for your own account.', 403)
    except (ValueError, ValidationError) as exc:
        return error('invalid_input', ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    if limited(request, 'request', phone):
        return error('too_many_attempts', 'Too many requests. Try again in 15 minutes.', 429)
    with transaction.atomic():
        user = User.objects.select_for_update().filter(phone=phone, is_active=True).first()
        if user:
            ticket = PasswordChangeRequest.objects.filter(user=user, status__in=['pending', 'approved']).first()
            if ticket and (ticket.phone != phone or (ticket.status == 'approved' and (
                ticket.expires_at <= timezone.now() or ticket.password_snapshot != user.get_session_auth_hash()
            ))):
                ticket.status = 'expired'
                ticket.code_hash = ticket.password_snapshot = ''
                ticket.save(update_fields=['status', 'code_hash', 'password_snapshot'])
                ticket = None
            if not ticket:
                PasswordChangeRequest.objects.create(user=user, phone=phone)
    # Never disclose whether a phone has an account or an approved request.
    return JsonResponse({'message': 'If this phone belongs to an active account, your request is awaiting administrator review. '
                         'Contact your administrator for a one-time code. Approval lasts two days.'})


@csrf_exempt
@never_cache
def complete(request):
    if request.method != 'POST':
        return error('method_not_allowed', 'Use POST.', 405)
    session = current_session(request)
    if 'Authorization' in request.headers and not session:
        return error('unauthorized', 'Please sign in again.', 401)
    try:
        data = body(request)
        phone = normalize_phone(data.get('phone', ''))
        code = data.get('code')
        password = data.get('password')
        if not isinstance(code, str) or not code.strip() or len(code) > 100:
            raise ValueError('Enter the one-time code provided by your administrator.')
        if not isinstance(password, str) or not password or len(password) > 256:
            raise ValueError('Enter a new password (up to 256 characters).')
    except (ValueError, ValidationError) as exc:
        return error('invalid_input', ' '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc))
    if session and session.user.phone != phone:
        return error('forbidden', 'Change the password for your own account.', 403)
    if limited(request, 'complete', phone):
        return error('too_many_attempts', 'Too many attempts. Try again in 15 minutes.', 429)
    with transaction.atomic():
        user = User.objects.select_for_update().filter(phone=phone, is_active=True).first()
        ticket = PasswordChangeRequest.objects.select_for_update().filter(user=user, phone=phone, status='approved').first() if user else None
        now = timezone.now()
        if (not ticket or ticket.expires_at <= now or ticket.failed_attempts >= 10
                or ticket.password_snapshot != user.get_session_auth_hash()):
            return error('invalid_approval', 'The code is invalid, expired or already used. Ask your administrator for approval.')
        if not secrets.compare_digest(ticket.code_hash, hashlib.sha256(code.strip().encode()).hexdigest()):
            ticket.failed_attempts += 1
            if ticket.failed_attempts >= 10:
                ticket.status = 'rejected'
                ticket.code_hash = ticket.password_snapshot = ''
            ticket.save(update_fields=['failed_attempts', 'status', 'code_hash', 'password_snapshot'])
            return error('invalid_approval', 'The code is invalid, expired or already used. Ask your administrator for approval.')
        try:
            validate_password(password, user)
        except ValidationError as exc:
            return error('invalid_password', ' '.join(exc.messages))
        user.set_password(password)
        user.save(update_fields=['password'])
        AuthSession.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
        ticket.status = 'used'
        ticket.completed_at = now
        ticket.code_hash = ticket.password_snapshot = ''
        ticket.save(update_fields=['status', 'completed_at', 'code_hash', 'password_snapshot'])
    return JsonResponse({'message': 'Password changed. Sign in with your new password.'})
