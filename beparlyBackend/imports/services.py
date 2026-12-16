import hashlib
import json
import uuid
from collections import OrderedDict

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError as SerializerError

from accounts.models import Business, BusinessMember
from accounts.team_policy import allows
from .domain import RowError, apply, issues_for, path_key, phone_key, prepare, require
from .models import ImportItem, ImportSession
from .schema import SPECS

EXPECTED_ERRORS = (ValueError, ValidationError, SerializerError)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def contact_preview(contact):
    return {'id': str(contact.pk), 'name': contact.name, 'phone': contact.phone,
            'is_customer': contact.is_customer, 'is_supplier': contact.is_supplier}


def permitted_fields(kind, member):
    return [f for f in SPECS[kind]['fields'] if not f['permission'] or allows(member, f['permission'])]


def authorize_session(session, member):
    require(member, SPECS[session.kind]['permission'])
    # A session is personal: raw uploads and matching contact details are never shared between staff.
    if session.actor_id != member.user_id:
        raise RowError('permission', 'Import session not found.')
    for item in session.items.all():
        for row in item.rows:
            for field in SPECS[session.kind]['fields']:
                if field['permission'] and row['values'].get(field['key']):
                    require(member, field['permission'])
        if item.contact:
            for role in ('customer', 'supplier'):
                if item.contact[f'is_{role}']:
                    require(member, f'contacts.{role}_view')


def duplicate_keys(kind, rows):
    keys = []
    for row in rows:
        v = row['values']
        if kind in ('products', 'variants'):
            keys.append(('sku', v.get('sku', '')))
            if v.get('barcode'):
                keys.append(('barcode', v['barcode'].casefold()))
        elif kind == 'packaging':
            keys.append(('package', (v.get('sku', ''), v.get('name', '').casefold())))
            if v.get('barcode'):
                keys.append(('barcode', v['barcode'].casefold()))
        elif kind == 'categories':
            keys.append(('category', '/'.join(filter(None, [path_key(v.get('parent_path', '')), v.get('name', '').casefold()]))))
        elif kind == 'locations':
            keys.append(('location', v.get('name', '').casefold()))
        else:
            if v.get('phone'):
                keys.append(('phone', phone_key(v['phone'])))
            else:
                keys.append(('contact', (v.get('name', '').casefold(), v.get('address', '').casefold())))
    if kind == 'variants':
        keys.append(('sku', rows[0]['values'].get('product_sku', '')))
    return keys


@transaction.atomic
def create_session(member, kind, filename, headers, rows, raw, command_id):
    Business.objects.select_for_update().get(pk=member.business_id)
    payload_hash = hashlib.sha256(kind.encode() + b'\0' + raw).hexdigest()
    prior = ImportSession.objects.filter(business_id=member.business_id, command_id=command_id).first()
    if prior:
        if prior.payload_hash != payload_hash or prior.actor_id != member.user_id:
            raise RowError('command', 'This command ID was used for a different upload.')
        authorize_session(prior, member)
        return prior
    # Do not persist or return protected financial fields in an unauthorized session.
    for row in rows:
        for field in SPECS[kind]['fields']:
            if field['permission'] and row['values'].get(field['key']):
                require(member, field['permission'])
    session = ImportSession.objects.create(business_id=member.business_id, actor=member.user,
        command_id=command_id, payload_hash=payload_hash, kind=kind, filename=filename[:255], headers=headers)
    groups = OrderedDict()
    for row in rows:
        key = row['values'].get('product_sku', '') if kind == 'variants' else row['number']
        groups.setdefault(key, []).append(row)
    work = list(groups.values())
    if kind == 'categories':
        work.sort(key=lambda group: (group[0]['values'].get('parent_path', '').count('/') + bool(group[0]['values'].get('parent_path')), group[0]['number']))
    seen, virtual_categories = set(), set()
    for position, group in enumerate(work):
        status, issues, contact = 'ready', [], None
        try:
            keys = duplicate_keys(kind, group)
            if len(set(keys)) != len(keys) or any(key in seen for key in keys):
                raise RowError('duplicate', 'Duplicate identity in this file. Keep one row per record / variant.')
            seen.update(keys)
            prepared = prepare(kind, group, member, virtual_categories)
            if kind == 'categories':
                virtual_categories.add(prepared['path'])
            if prepared.get('action') == 'role':
                status, contact = 'confirmation', contact_preview(prepared['contact'])
        except EXPECTED_ERRORS as exc:
            status, issues = 'rejected', issues_for(exc, group)
        ImportItem.objects.create(session=session, position=position, rows=group, status=status, issues=issues, contact=contact)
    return session


def process_batch(session, member, approved_contacts):
    if not isinstance(approved_contacts, list) or any(not isinstance(v, str) for v in approved_contacts):
        raise RowError('confirmation', 'Choose contacts to approve.')
    approvals = sorted(set(approved_contacts))
    confirmation_hash = digest(approvals)
    with transaction.atomic():
        Business.objects.select_for_update().get(pk=member.business_id)
        session = ImportSession.objects.select_for_update().get(pk=session.pk)
        authorize_session(session, member)
        candidates = {item.contact['id'] for item in session.items.all() if item.contact}
        if set(approvals) - candidates:
            raise RowError('confirmation', 'Only approve contacts shown in this preview.')
        if session.confirmation_hash and session.confirmation_hash != confirmation_hash:
            raise RowError('confirmation', 'Resume with the original contact confirmations. Start a new upload to change them.')
        session.confirmation_hash = confirmation_hash
        session.approved_contacts = approvals
        if session.status == 'completed':
            return session
        session.status = 'importing'
        session.save(update_fields=['confirmation_hash', 'approved_contacts', 'status', 'updated_at'])
    positions = list(session.items.filter(status__in=['ready', 'confirmation']).values_list('position', flat=True)[:50])
    for position in positions:
        # Every item has its own durable commit. Never hold a request-wide transaction.
        with transaction.atomic():
            Business.objects.select_for_update().get(pk=member.business_id)
            item = ImportItem.objects.select_for_update().get(session=session, position=position)
            if item.status not in ('ready', 'confirmation'):
                continue
            current = BusinessMember.objects.select_related('business', 'user', 'team_role').get(pk=member.pk)
            try:
                with transaction.atomic():
                    prepared = prepare(session.kind, item.rows, current)
                    if prepared.get('action') == 'role':
                        contact = contact_preview(prepared['contact'])
                        if contact != item.contact:
                            raise RowError('phone', 'The matching contact changed after preview. Upload again to review it.')
                        if contact['id'] not in approvals:
                            raise RowError('confirmation', 'Adding this contact role was not approved.')
                    elif item.status == 'confirmation':
                        raise RowError('phone', 'The matching contact changed after preview. Upload again to review it.')
                    command = uuid.uuid5(session.command_id, str(item.position))
                    item.result_ids = apply(session.kind, prepared, current, command)
                    item.status = 'role_added' if prepared.get('action') == 'role' else 'created'
                    item.issues = []
            except EXPECTED_ERRORS as exc:
                item.status, item.issues = 'rejected', issues_for(exc, item.rows)
            except IntegrityError:
                item.status = 'rejected'
                item.issues = issues_for(RowError('duplicate', 'A matching record was created or changed. Review existing records before retrying.'), item.rows)
            item.save(update_fields=['result_ids', 'status', 'issues'])
    with transaction.atomic():
        Business.objects.select_for_update().get(pk=member.business_id)
        session = ImportSession.objects.select_for_update().get(pk=session.pk)
        if not session.items.filter(status__in=['ready', 'confirmation']).exists():
            session.status = 'completed'
            session.save(update_fields=['status', 'updated_at'])
    return session


def serialize(session, page=1):
    items = list(session.items.all())
    totals = {key: 0 for key in ('ready', 'confirmation', 'created', 'role_added', 'rejected')}
    for item in items:
        totals[item.status] += len(item.rows)
    page_size = 25
    # Problems first, then role approvals, then ready / completed records.
    order = {'rejected': 0, 'confirmation': 1, 'ready': 2, 'role_added': 3, 'created': 4}
    items.sort(key=lambda i: (order[i.status], i.position))
    return {'id': str(session.pk), 'kind': session.kind, 'filename': session.filename,
            'status': session.status, 'created_at': session.created_at.isoformat(), 'totals': totals,
            'approved_contacts': session.approved_contacts, 'page': page, 'pages': max(1, (len(items) + page_size - 1) // page_size),
            'items': [{'position': i.position, 'rows': i.rows, 'status': i.status, 'issues': i.issues,
                       'contact': i.contact, 'result_ids': i.result_ids} for i in items[(page - 1) * page_size:page * page_size]]}
