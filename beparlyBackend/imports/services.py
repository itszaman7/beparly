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
    return [f for f in SPECS[kind]['fields'] if not f.get('legacy') and
            (not f['permission'] or allows(member, f['permission']))]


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
            if v.get('sku'):
                keys.append(('sku', v['sku']))
            elif kind == 'products' and len(rows) == 1 and not (v.get('color') or v.get('size')):
                keys.append(('product_name', v['name'].casefold()))
            if v.get('barcode'):
                keys.append(('barcode', v['barcode'].casefold()))
        elif kind == 'packaging':
            if v.get('barcode'):
                keys.append(('barcode', v['barcode'].casefold()))
        elif kind == 'locations':
            keys.append(('location', v.get('name', '').casefold()))
        elif kind in ('customers', 'suppliers'):
            if v.get('phone'):
                keys.append(('phone', phone_key(v['phone'])))
            else:
                keys.append(('contact', (v.get('name', '').casefold(), v.get('address', '').casefold())))
    if kind == 'variants':
        keys.append(('sku', rows[0]['values'].get('product_sku', '')))
    return keys


def category_order(work):
    pending = sorted(work, key=lambda group: (path_key(group[0]['values'].get('parent_path', '')).count('/')
                                             + bool(group[0]['values'].get('parent_path')), group[0]['number']))
    while pending:
        names = {group[0]['values']['name'].casefold() for group in pending}
        for i, group in enumerate(pending):
            parent = group[0]['values'].get('parent_name', '').casefold().rsplit('/', 1)[-1].strip()
            if parent not in names:
                yield pending.pop(i)
                break
        else:
            yield from pending
            break


def linked_preview(prepared):
    review = {}
    if prepared.get('confirm_product'):
        product = prepared['product']
        review['product'] = {'id': f'product:{product.pk}', 'name': product.name, 'sku': product.sku}
    if prepared.get('category'):
        review['category_id'] = str(prepared['category'].pk)
    if prepared.get('supplier'):
        review['supplier_id'] = str(prepared['supplier'].pk)
    if prepared.get('variant'):
        review['variant_id'] = str(prepared['variant'].pk)
    if prepared.get('new_category'):
        review['new_category'] = prepared['new_category'].validated_data['name']
    if prepared.get('new_supplier'):
        review['new_supplier'] = prepared['new_supplier']
    stocks = [stock for stock in prepared.get('stocks', [prepared.get('stock')]) if stock]
    if stocks:
        review['stock'] = [{'quantity': str(s['quantity']), 'location': s['location'].name, 'id': s['location'].pk}
                           for s in stocks]
    return review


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
    populate_preview(session, member, rows, {})
    return session


def populate_preview(session, member, rows, selections):
    kind = session.kind
    groups = OrderedDict()
    variant_names = {row['values']['name'].casefold() for row in rows
                     if kind == 'products' and (row['values'].get('color') or row['values'].get('size'))}
    for row in rows:
        key = row['number']
        if kind == 'variants':
            key = row['values'].get('product_sku', '')
        elif kind == 'products' and row['values']['name'].casefold() in variant_names:
            key = row['values']['name'].casefold()
        groups.setdefault(key, []).append(row)
    work = list(groups.values())
    if kind == 'categories':
        work = category_order(work)
    seen, virtual_categories = set(), set()
    items = []
    for position, group in enumerate(work):
        status, issues, contact, review = 'ready', [], None, {}
        selected = selections.get(group[0]['number'], {})
        try:
            keys = duplicate_keys(kind, group)
            if len(set(keys)) != len(keys) or any(key in seen for key in keys):
                raise RowError('duplicate', 'Duplicate identity in this file. Keep one row per record / variant.')
            seen.update(keys)
            prepared = prepare(kind, group, member, virtual_categories, selected)
            if kind == 'categories':
                if prepared['path'] in virtual_categories:
                    raise RowError('name', 'This category is repeated in the file.')
                virtual_categories.add(prepared['path'])
            if kind == 'packaging':
                package = ('package', str(prepared['variant'].pk), group[0]['values']['name'].casefold())
                if package in seen:
                    raise RowError('name', 'This package is repeated for the same product or variant.')
                seen.add(package)
            review = linked_preview(prepared)
            if prepared.get('action') == 'role':
                status, contact = 'confirmation', contact_preview(prepared['contact'])
            elif review.get('product'):
                status = 'confirmation'
        except EXPECTED_ERRORS as exc:
            status, issues = 'rejected', issues_for(exc, group)
        items.append(ImportItem(session=session, position=position, rows=group, status=status,
                                issues=issues, contact=contact, review={**review, 'selected': selected}))
    ImportItem.objects.bulk_create(items)


@transaction.atomic
def resolve_choice(session, member, position, field, value):
    if type(position) is not int or not isinstance(field, str) or not isinstance(value, str):
        raise RowError('confirmation', 'Choose one of the matches shown in review.')
    Business.objects.select_for_update().get(pk=member.business_id)
    session = ImportSession.objects.select_for_update().get(pk=session.pk)
    authorize_session(session, member)
    if session.status != 'review':
        raise RowError('confirmation', 'Matches can only be changed before importing.')
    items = list(session.items.all())
    item = next((i for i in items if i.position == position), None)
    if not item:
        raise RowError('confirmation', 'This row is no longer in the preview.')
    if item.review.get('selected', {}).get(field) == value:
        return session
    if not any(issue['field'] == field and any(c['value'] == value for c in issue.get('choices', []))
               for issue in item.issues):
        raise RowError('confirmation', 'Choose one of the matches shown in review.')
    selected = {i.rows[0]['number']: i.review.get('selected', {}) for i in items}
    selected[item.rows[0]['number']][field] = value
    rows = sorted((row for i in items for row in i.rows), key=lambda row: row['number'])
    session.items.all().delete()
    populate_preview(session, member, rows, selected)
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
        candidates = {target['id'] for item in session.items.all()
                      if (target := item.contact or item.review.get('product'))}
        if set(approvals) - candidates:
            raise RowError('confirmation', 'Only approve matches shown in this preview.')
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
                    prepared = prepare(session.kind, item.rows, current, selections=item.review.get('selected'))
                    if prepared.get('action') == 'role':
                        contact = contact_preview(prepared['contact'])
                        if contact != item.contact:
                            raise RowError('phone', 'The matching contact changed after preview. Upload again to review it.')
                        if contact['id'] not in approvals:
                            raise RowError('confirmation', 'Adding this contact role was not approved.')
                    elif item.contact:
                        raise RowError('phone', 'The matching contact changed after preview. Upload again to review it.')
                    review = linked_preview(prepared)
                    if item.review.get('product') != review.get('product'):
                        raise RowError('name', 'The matching product changed after preview. Upload again to review it.')
                    if review.get('product') and review['product']['id'] not in approvals:
                        raise RowError('confirmation', 'Adding variants to this product was not approved.')
                    for key, field in (('stock', 'stock_location'), ('supplier_id', 'supplier'),
                                       ('category_id', 'category'), ('variant_id', 'product_name')):
                        if key in item.review and item.review[key] != review.get(key):
                            raise RowError(field, 'The match changed after preview. Upload again to review it.')
                    for key, field in (('new_supplier', 'supplier'), ('new_category', 'category')):
                        if review.get(key) and review[key] != item.review.get(key):
                            raise RowError(field, 'This would create a new record. Upload again to review it.')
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
    additions = {}
    for key in ('new_category', 'new_supplier'):
        names = {}
        for item in items:
            if item.status in ('ready', 'confirmation') and item.review.get(key):
                name = item.review[key]
                names.setdefault(name.casefold(), name)
        additions[key] = sorted(names.values(), key=str.casefold)
    return {'id': str(session.pk), 'kind': session.kind, 'filename': session.filename,
            'status': session.status, 'created_at': session.created_at.isoformat(), 'totals': totals,
            'approved_contacts': session.approved_contacts, 'additions': additions,
            'page': page, 'pages': max(1, (len(items) + page_size - 1) // page_size),
            'items': [{'position': i.position, 'rows': i.rows, 'status': i.status, 'issues': i.issues,
                       'contact': i.contact, 'review': i.review,
                       'result_ids': i.result_ids} for i in items[(page - 1) * page_size:page * page_size]]}
