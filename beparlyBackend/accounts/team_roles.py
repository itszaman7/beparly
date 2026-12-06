from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from audit.models import AuditEvent

from .models import Business, BusinessMember, TeamRole
from .team_policy import PERMISSIONS, TEAM_ASSIGN, TEAM_INVITE, allows, can_delegate_role, can_manage_employee
from .views import body, current_member, current_session, error


def serialize(role):
    return {'id': role.pk, 'name': role.name, 'permissions': role.permissions,
            'sales_scope': role.sales_scope, 'revision': role.revision,
            'preserves_legacy_access': role.preserves_legacy_access}


@csrf_exempt
@transaction.atomic
def roles(request, business_id, role_id=None):
    session = current_session(request)
    if not session:
        return error('unauthorized', 'Please sign in.', 401)
    member = current_member(session, business_id)
    if not member:
        return error('forbidden', 'You cannot manage roles in this business.', 403)
    is_owner = member.role == BusinessMember.OWNER
    if not is_owner and not (
        request.method == 'GET' and role_id is None and (allows(member, TEAM_ASSIGN) or allows(member, TEAM_INVITE))
    ):
        return error('forbidden', 'Only business owners can manage role definitions.', 403)
    available = TeamRole.objects.filter(business_id=business_id)
    if request.method == 'GET' and role_id is None:
        return JsonResponse({'roles': [serialize(role) for role in available.order_by('name') if can_delegate_role(member, role)],
                             'permissions': sorted(PERMISSIONS)})
    Business.objects.select_for_update().filter(pk=business_id).first()
    member = current_member(session, business_id)
    if not member or member.role != BusinessMember.OWNER:
        return error('forbidden', 'Only business owners can manage role definitions.', 403)
    if (request.method, role_id is None) not in {('POST', True), ('PATCH', False), ('DELETE', False)}:
        return error('method_not_allowed', 'Use GET, POST, PATCH or DELETE on the appropriate URL.', 405)
    role = available.filter(pk=role_id).first() if role_id else TeamRole(business_id=business_id)
    if role is None:
        return error('not_found', 'Role not found.', 404)
    if role.preserves_legacy_access:
        return error('forbidden', 'Create a custom role to replace existing access.', 403)
    if request.method == 'DELETE':
        if role.members.exists() or role.teamverification_set.exists():
            return error('role_in_use', 'This role is linked to employees or invitations.', 409)
        before = serialize(role)
        role.delete()
        AuditEvent.objects.create(
            business_id=business_id, actor=session.user, entity_type='team_role',
            entity_id=str(role_id), subject=before['name'], action='deleted',
            changes={'before': before, 'after': None},
        )
        return JsonResponse({'id': role_id})
    try:
        data = body(request)
    except ValueError as exc:
        return error('invalid_input', str(exc))
    if not isinstance(data, dict):
        return error('invalid_input', 'Send a role object.')
    name, permissions = data.get('name'), data.get('permissions')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        return error('invalid_input', 'Enter a role name of up to 100 characters.')
    if not isinstance(permissions, list) or any(
        not isinstance(value, str) or value not in PERMISSIONS for value in permissions
    ):
        return error('invalid_input', 'Choose permissions from the role catalog.')
    if role_id and data.get('revision') != role.revision:
        return error('stale_role', 'Reload the role before saving.', 409)
    if {'sales.view_own', 'sales.view_all'} <= set(permissions):
        return error('invalid_input', 'Choose one sales history scope.')
    before = serialize(role) if role_id else None
    role.name = name.strip()
    role.permissions = sorted(set(permissions))
    if role_id:
        role.revision += 1
    try:
        with transaction.atomic():
            role.save()
    except IntegrityError:
        return error('duplicate_role', 'A role with this name already exists.', 409)
    result = serialize(role)
    AuditEvent.objects.create(
        business_id=business_id, actor=session.user, entity_type='team_role',
        entity_id=str(role.pk), subject=role.name, action='updated' if role_id else 'created',
        changes={'before': before, 'after': result},
    )
    return JsonResponse({'role': result}, status=200 if role_id else 201)


@csrf_exempt
@transaction.atomic
def assign_role(request, business_id, user_id):
    if request.method != 'PATCH':
        return error('method_not_allowed', 'Use PATCH.', 405)
    session = current_session(request)
    if not session:
        return error('unauthorized', 'Please sign in.', 401)
    owner = current_member(session, business_id)
    if not owner or not allows(owner, TEAM_ASSIGN):
        return error('forbidden', 'Your role cannot assign roles.', 403)
    Business.objects.select_for_update().filter(pk=business_id).first()
    owner = current_member(session, business_id)
    if not owner or not allows(owner, TEAM_ASSIGN):
        return error('forbidden', 'Your role cannot assign roles.', 403)
    try:
        data = body(request)
    except ValueError as exc:
        return error('invalid_input', str(exc))
    if not isinstance(data, dict) or type(data.get('role_id')) is not int:
        return error('invalid_input', 'Choose a role.')
    role = TeamRole.objects.filter(business_id=business_id, pk=data['role_id']).first()
    if not role:
        return error('not_found', 'Role not found.', 404)
    if role.preserves_legacy_access:
        return error('forbidden', 'Choose a custom role.', 403)
    if not can_delegate_role(owner, role):
        return error('forbidden', 'This role is outside your authority.', 403)
    target = BusinessMember.objects.select_for_update().filter(
        business_id=business_id, user_id=user_id, role=BusinessMember.EMPLOYEE,
    ).first()
    if not target:
        return error('not_found', 'Employee not found.', 404)
    if not can_manage_employee(owner, target):
        return error('forbidden', 'This employee is outside your authority.', 403)
    if target.team_role_id != role.pk:
        before = target.team_role_id
        target.team_role = role
        target.save(update_fields=['team_role'])
        AuditEvent.objects.create(
            business_id=business_id, actor=session.user, entity_type='business_member',
            entity_id=str(target.pk), action='role_assigned',
            changes={'before': {'team_role_id': before}, 'after': {'team_role_id': role.pk}},
        )
    return JsonResponse({'id': user_id, 'team_role_id': role.pk})
