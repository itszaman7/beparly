import csv
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.cell import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from .schema import MAX_BYTES, MAX_ROWS, SPECS

MIME = {'csv': 'text/csv; charset=utf-8', 'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
SAMPLE_PREFIX = '[Sample row] '


def safe_text(value):
    value = str(value if value is not None else '')
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else value


def render_file(headers, rows, output, *, instructions=None, sample=None):
    sample_row = [SAMPLE_PREFIX + str(sample[0]), *sample[1:]] if sample else None
    if output == 'csv':
        stream = StringIO(newline='')
        writer = csv.writer(stream)
        writer.writerow(headers)
        if sample_row:
            writer.writerow([safe_text(v) for v in sample_row])
        writer.writerows([[safe_text(v) for v in row] for row in rows])
        return b'\xef\xbb\xbf' + stream.getvalue().encode('utf-8')
    book = Workbook()
    sheet = book.active
    sheet.title = 'Data'
    sheet.append(headers)
    if sample_row:
        sheet.append([str(v) for v in sample_row])
    for row in rows:
        sheet.append([str(v if v is not None else '') for v in row])
    if instructions is not None:
        guide = book.create_sheet('Instructions')
        guide.append(['Column', 'Required', 'Guidance'])
        for f in instructions:
            guide.append([f.get('header', f['key']), 'Yes' if f['required'] else 'No', f['help'] or f['label']])
        guide.append(['Sample row', '', 'Start entering your records below the marked sample row. The importer skips it automatically.'])
        guide.append(['Limits', '', '1,000 data rows; 5 MB. Use plain values without formulas.'])
        if sample:
            example = book.create_sheet('Examples')
            example.append(headers)
            example.append([str(v) for v in sample])
    for page in book:
        page.freeze_panes = 'A2'
        for cell in page[1]:
            cell.font = Font(color='FFFFFF', bold=True)
            cell.fill = PatternFill('solid', fgColor='006D64')
        for column in page.columns:
            page.column_dimensions[column[0].column_letter].width = 25
            for cell in column:
                cell.number_format = '@'
                # Explicit string cells preserve +880 phones and cannot execute formulas.
                if cell.value is not None:
                    cell.data_type = 's'
        if page.title == 'Data':
            # Blank template input cells must preserve phone/SKU leading zeros too.
            for col in range(1, len(headers) + 1):
                for row in range(2, MAX_ROWS + (3 if sample_row else 2)):
                    page.cell(row, col).number_format = '@'
    if sample_row:
        sheet.column_dimensions['A'].width = 34
        for cell in sheet[2]:
            cell.fill = PatternFill('solid', fgColor='E8F2F0')
    advanced = [i for i, f in enumerate(instructions or (), 1) if f.get('advanced')]
    if advanced:
        start, end = get_column_letter(advanced[0]), get_column_letter(advanced[-1])
        sheet.column_dimensions.group(start, end, outline_level=1, hidden=True)
        sheet.column_dimensions[get_column_letter(advanced[-1] + 1)].collapsed = True
        guide.append(['Optional fields', '', 'Expand the grouped columns on the Data sheet. Leave the attribute columns blank for regular products.'])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def parse_file(upload, kind, *, detect_legacy=False):
    suffix = Path(upload.name).suffix.lower()
    if suffix not in ('.csv', '.xlsx'):
        raise ValueError('Choose an Excel (.xlsx) or UTF-8 CSV file.')
    data = upload.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError('Choose a nonempty file no larger than 5 MB.')
    try:
        if suffix == '.csv':
            text = data.decode('utf-8-sig')
            if '\x00' in text:
                raise ValueError('CSV must be UTF-8 text.')
            records = list(csv.reader(StringIO(text, newline=''), strict=True))
        else:
            with ZipFile(BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 200 or sum(e.file_size for e in entries) > 25 * 1024 * 1024:
                    raise ValueError('The workbook expands beyond the safe size limit. Split it into smaller files.')
                if any('vbaProject' in e.filename or 'externalLinks/' in e.filename for e in entries):
                    raise ValueError('Macros and external workbook links are not supported.')
            book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
            try:
                if 'Data' not in book.sheetnames:
                    raise ValueError('Use the template Data sheet.')
                sheet = book['Data']
                records = []
                # Reset untrusted worksheet dimensions; stop scanning after a bounded number of rows.
                sheet.reset_dimensions()
                for index, row in enumerate(sheet.iter_rows()):
                    if index > MAX_ROWS + 1:
                        raise ValueError('A file can contain up to 1,000 rows. Split larger files.')
                    if len(row) > 64:
                        raise ValueError('The file has too many columns.')
                    if any(c.data_type in ('f', 'e') for c in row):
                        raise ValueError('Replace spreadsheet formulas and errors with plain values.')
                    records.append([str(c.value) if c.value is not None else '' for c in row])
            finally:
                book.close()
    except (UnicodeError, csv.Error, BadZipFile, KeyError, OSError, TypeError, ParseError, InvalidFileException, EOFError) as exc:
        raise ValueError('The file could not be read. Use a fresh template and plain values.') from exc
    if not records:
        raise ValueError('The file is empty.')
    headers = [str(v).strip() for v in records[0]]
    while headers and not headers[-1]:
        headers.pop()
    if not headers or len(headers) > 64 or len(set(headers)) != len(headers) or any(not h for h in headers):
        raise ValueError('Column headers must be nonempty and unique.')
    if detect_legacy and kind == 'products' and any(h.casefold() in ('product_sku', 'parent sku') for h in headers):
        kind = 'variants'
    fields = SPECS[kind]['fields']
    aliases = {value.casefold(): f['key'] for f in fields
               for value in (f['key'], f['label']) if not f['key'].startswith('attribute.')}
    if kind in ('products', 'variants'):
        aliases['retail price'] = 'retail_price'
    headers = [aliases.get(header.casefold(), header) for header in headers]
    if len(headers) != len(set(headers)):
        raise ValueError('Two columns refer to the same field. Keep only one.')
    # Allow a corrected rejected-row export to be uploaded again with its notes.
    metadata = {'source_row', 'error'} if headers[-2:] == ['source_row', 'error'] else set()
    allowed = {f['key'] for f in fields if not f['key'].startswith('attribute.')} | metadata
    attrs = [h[10:] for h in headers if h.startswith('attribute.')]
    if (kind != 'variants' and attrs) or any(h not in allowed and not (kind == 'variants' and h.startswith('attribute.')) for h in headers):
        raise ValueError('Unrecognized columns. Keep the template column names unchanged.')
    required = {f['key'] for f in fields if f['required'] and not f['key'].startswith('attribute.')}
    if required - set(headers):
        raise ValueError('Missing required columns: ' + ', '.join(sorted(required - set(headers))))
    if kind == 'variants' and (not 1 <= len(attrs) <= 8 or any(not a.strip() or len(a) > 80 for a in attrs) or len({a.casefold() for a in attrs}) != len(attrs)):
        raise ValueError('Use one to eight unique attribute.<name> columns.')
    rows = []
    sample_key = {'variants': 'product_sku', 'packaging': 'product_name'}.get(kind, 'name')
    sample_found = False
    for number, raw in enumerate(records[1:], 2):
        if not any(str(v).strip() for v in raw):
            continue
        if len(raw) > len(headers) and any(str(v).strip() for v in raw[len(headers):]):
            raise ValueError(f'Row {number} has more values than column headers.')
        values = {h: str(raw[i]).strip() if i < len(raw) else '' for i, h in enumerate(headers) if h not in metadata}
        if not any(values.values()):
            continue
        if values.get(sample_key, '').startswith(SAMPLE_PREFIX):
            if sample_found:
                raise ValueError('Keep only one marked sample row and enter your own records on separate rows.')
            sample_found = True
            continue
        if suffix == '.csv':
            # Undo only the export's formula-protection escape, never arbitrary quoting.
            values = {h: value[1:] if value.startswith("'") and value[1:].lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else value
                      for h, value in values.items()}
        if any(value.startswith('=') for value in values.values()):
            raise ValueError(f'Row {number} contains a formula. Replace it with a plain value.')
        rows.append({'number': number, 'values': values})
        if len(rows) > MAX_ROWS or number > MAX_ROWS + 2:
            raise ValueError('A file can contain up to 1,000 rows. Split larger files.')
    if not rows:
        if sample_found:
            raise ValueError('Add your own records below the sample row before uploading.')
        raise ValueError('Add at least one data row below the headers.')
    headers = [h for h in headers if h not in metadata]
    if detect_legacy:
        return headers, rows, data, kind
    return headers, rows, data
