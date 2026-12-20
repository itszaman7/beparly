import uuid

from django.http import HttpResponse, JsonResponse
from rest_framework.parsers import MultiPartParser
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView

from accounts.views import current_member, current_session, error
from accounts.team_policy import allows
from .domain import RowError, require
from .files import MIME, parse_file, render_file
from .models import ImportSession
from .schema import MAX_BYTES, MAX_ROWS, SPECS, attribute_pairs, field
from .services import authorize_session, create_session, permitted_fields, process_batch, resolve_choice, serialize


class ImportNegotiation(DefaultContentNegotiation):
    def select_renderer(self, request, renderers, format_suffix=None):
        # `format=xlsx/csv` selects a file, not a DRF response renderer.
        return renderers[0], renderers[0].media_type


class ImportView(APIView):
    authentication_classes = []
    permission_classes = []
    renderer_classes = [JSONRenderer]
    content_negotiation_class = ImportNegotiation

    def dispatch(self, request, *args, **kwargs):
        try:
            return super().dispatch(request, *args, **kwargs)
        except RowError as exc:
            return error('forbidden' if exc.field == 'permission' else 'invalid_import', str(exc), 403 if exc.field == 'permission' else 400)
        except ValueError as exc:
            return error('invalid_import', str(exc), 400)

    def member(self, request, business_id):
        session = current_session(request)
        if not session:
            return None, error('unauthorized', 'Please sign in.', 401)
        member = current_member(session, business_id)
        if not member:
            return None, error('not_found', 'Business not found.', 404)
        return member, None

    def session(self, member, session_id):
        session = ImportSession.objects.filter(pk=session_id, business_id=member.business_id, actor=member.user).first()
        if session:
            authorize_session(session, member)
        return session


class ImportTypes(ImportView):
    def get(self, request, business_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        types = [{'kind': kind, 'label': spec['label'], 'description': spec['description'],
                  'prerequisites': spec['prerequisites'], 'fields': permitted_fields(kind, member)}
                 for kind, spec in SPECS.items() if kind != 'variants' and allows(member, spec['permission'])]
        return JsonResponse({'types': types, 'max_rows': MAX_ROWS, 'max_bytes': MAX_BYTES})


def attachment(data, filename, output):
    response = HttpResponse(data, content_type=MIME[output])
    response['Content-Disposition'] = f'attachment; filename="{filename}.{output}"'
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


class ImportTemplate(ImportView):
    def get(self, request, business_id, kind):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        if kind not in SPECS:
            return error('not_found', 'Import type not found.', 404)
        require(member, SPECS[kind]['permission'])
        output = request.query_params.get('format', 'xlsx')
        if output not in MIME:
            raise ValueError('Choose xlsx or csv.')
        fields = permitted_fields(kind, member)
        if kind in ('products', 'packaging') and 'attribute_count' in request.query_params:
            count = int(request.query_params['attribute_count'])
            fields = [f for f in fields if not attribute_pairs([f['key']])]
            if count < 0 or len(fields) + count * 2 > 16384:
                raise ValueError('Choose an attribute count that fits the spreadsheet column limit.')
            for number in range(1, count + 1):
                fields.extend([field(f'attribute_{number}', f'Attribute {number}'),
                               field(f'attribute_value_{number}', f'Value {number}')])
        fields = [{**f, 'header': f['label'] if SPECS[kind].get('friendly') else f['key']} for f in fields]
        headers = [f['header'] for f in fields]
        sample = {f['key']: f['example'] for f in fields}
        if kind == 'products':
            sample = {'name': 'USB drive', 'category': 'Electronics', 'attribute_1': 'Storage',
                      'attribute_value_1': '64 GB', 'attribute_2': 'Connector', 'attribute_value_2': 'USB-C',
                      'retail_price': '700', 'purchase_price': '550', 'opening_quantity': '5',
                      'supplier': 'Rahman Traders'}
        elif kind == 'categories':
            sample = {'name': 'Basmati', 'parent_name': 'Rice'}
        data = render_file(headers, [], output, instructions=fields,
                           sample=[sample.get(f['key'], '') for f in fields])
        return attachment(data, f'{kind}-template', output)


class ImportSessions(ImportView):
    parser_classes = [MultiPartParser]

    def get(self, request, business_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        sessions = ImportSession.objects.filter(business_id=business_id, actor=member.user).order_by('-created_at')[:10]
        return JsonResponse({'sessions': [{'id': str(s.pk), 'kind': s.kind, 'filename': s.filename,
                                          'status': s.status, 'created_at': s.created_at.isoformat()}
                                         for s in sessions if allows(member, SPECS[s.kind]['permission'])]})

    def post(self, request, business_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        kind = request.data.get('kind')
        if kind not in SPECS:
            raise ValueError('Choose a supported import type.')
        require(member, SPECS[kind]['permission'])
        upload = request.FILES.get('file')
        if not upload:
            raise ValueError('Choose a completed template to upload.')
        try:
            command_id = uuid.UUID(request.headers.get('X-Command-ID', ''))
        except ValueError:
            raise ValueError('Send a valid X-Command-ID.')
        headers, rows, raw, kind = parse_file(upload, kind, detect_legacy=True)
        require(member, SPECS[kind]['permission'])
        session = create_session(member, kind, upload.name, headers, rows, raw, command_id)
        return JsonResponse(serialize(session), status=201)


class ImportDetail(ImportView):
    def get(self, request, business_id, session_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        session = self.session(member, session_id)
        if not session:
            return error('not_found', 'Import session not found.', 404)
        page = int(request.query_params.get('page', 1))
        if not 1 <= page <= 1000:
            raise ValueError('Choose a valid page.')
        return JsonResponse(serialize(session, page))


class ImportProcess(ImportView):
    def post(self, request, business_id, session_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        session = self.session(member, session_id)
        if not session:
            return error('not_found', 'Import session not found.', 404)
        if not isinstance(request.data, dict):
            raise ValueError('Send contact confirmations as an object.')
        session = process_batch(session, member, request.data.get('approved_contacts', []))
        return JsonResponse(serialize(session))


class ImportResolve(ImportView):
    def post(self, request, business_id, session_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        session = self.session(member, session_id)
        if not session:
            return error('not_found', 'Import session not found.', 404)
        if not isinstance(request.data, dict):
            raise ValueError('Choose a match shown in review.')
        result = resolve_choice(session, member, request.data.get('position'),
                                request.data.get('field'), request.data.get('value'))
        return JsonResponse(serialize(result))


class ImportErrors(ImportView):
    def get(self, request, business_id, session_id):
        member, problem = self.member(request, business_id)
        if problem:
            return problem
        session = self.session(member, session_id)
        if not session:
            return error('not_found', 'Import session not found.', 404)
        output = request.query_params.get('format', 'xlsx')
        if output not in MIME:
            raise ValueError('Choose xlsx or csv.')
        rows = []
        for item in session.items.filter(status='rejected'):
            for row in item.rows:
                messages = '; '.join(f"{issue['field']}: {issue['message']}" for issue in item.issues if issue['row'] == row['number'])
                rows.append([row['values'].get(h, '') for h in session.headers] + [row['number'], messages])
        data = render_file(session.headers + ['source_row', 'error'], rows, output)
        return attachment(data, f'{session.kind}-errors', output)
