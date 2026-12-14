"""Formatted A4 and Excel output for report documents."""
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as WorkbookImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image as PdfImage, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from sales.documents import INK as PRINT_INK, LINE as PRINT_LINE, MUTED as PRINT_MUTED, PALE as PRINT_PALE
from sales.quotation_documents import _font as bengali_document_font

MIME_TYPES = {'pdf': 'application/pdf',
              'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
INK = '17322F'
TEAL = '006D64'
PALE = 'E8F4F0'
STRIPE = 'F5F8F7'
GRID = 'D7E4DF'
WARNING = '804512'
NUMERIC = {'money', 'quantity'}


def display(value, kind='text'):
    if value is None:
        return '—'
    if kind not in NUMERIC:
        return str(value)
    amount = Decimal(str(value))
    whole, _, fraction = f'{abs(amount):,f}'.partition('.')
    fraction = fraction.rstrip('0').ljust(2 if kind == 'money' else 0, '0')
    result = f'{whole}.{fraction}' if fraction else whole
    return f'({result})' if amount < 0 else result


def context_rows(document):
    currency = [('Currency', document['currency'])] if document['currency'] else []
    return [('Issue date', document['issued_on']), *currency, *document['filters']]


def render_pdf(document, *, logo=None):
    buffer = BytesIO()
    columns = document['columns']
    page_size = landscape(A4) if len(columns) >= 6 else A4
    font = bengali_document_font()
    doc = SimpleDocTemplate(buffer, pagesize=page_size, leftMargin=32, rightMargin=32,
                            topMargin=35, bottomMargin=40, title=document['title'], author=document['business'])

    def style(name, size, tint=PRINT_INK, align=0):
        return ParagraphStyle(name, fontName=font, fontSize=size, leading=size * 1.45, textColor=tint,
                              alignment=align, shaping=1)

    regular = style('Report text', 8)
    numeric = style('Report figures', 8, align=TA_RIGHT)
    heading = style('Report column', 8, PRINT_MUTED)
    numeric_heading = style('Report numeric column', 8, PRINT_MUTED, TA_RIGHT)
    emphasis = style('Report total', 9)
    emphasis_numeric = style('Report total figures', 9, align=TA_RIGHT)

    def paragraph(value, appearance=regular):
        return Paragraph(escape(str(value)).replace('\n', '<br/>'), appearance)

    identity = [paragraph(document['business'], style('Report business', 11)),
                Spacer(1, 3), paragraph(document['title'], style('Report title', 21))]
    if logo:
        mark = PdfImage(BytesIO(logo), width=86, height=45, kind='proportional', hAlign='LEFT')
        logo_column = mark.drawWidth + 14
        masthead = Table([[mark, identity]], colWidths=(logo_column, doc.width - 12 - logo_column))
        masthead.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                      ('LEFTPADDING', (0, 0), (-1, -1), 0),
                                      ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                                      ('TOPPADDING', (0, 0), (-1, -1), 0),
                                      ('BOTTOMPADDING', (0, 0), (-1, -1), 0)]))
        story = [masthead]
    else:
        story = identity
    story.extend([Spacer(1, 9), paragraph(document['period'], style('Report period', 10, PRINT_MUTED))])
    metadata = style('Report metadata', 8, PRINT_MUTED)
    for label, value in context_rows(document):
        story.append(paragraph(f'{label}: {value}', metadata))
    for notice in document['notices']:
        story.extend([Spacer(1, 6), paragraph(notice, style('Report notice', 9))])
    if document['summary']:
        story.append(Spacer(1, 10))
        summary = Table([[paragraph(line['label'], emphasis if line['emphasis'] else regular),
                          paragraph(display(line['value'], line['kind']),
                                    emphasis_numeric if line['emphasis'] else numeric)]
                         for line in document['summary']], colWidths=(doc.width * .69, doc.width * .31))
        summary.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), .35, PRINT_LINE),
                                     ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                     *[('BACKGROUND', (0, row), (-1, row), PRINT_PALE)
                                       for row, line in enumerate(document['summary']) if line['emphasis']]]))
        story.append(summary)
    story.extend([Spacer(1, 15), paragraph(document['section'], emphasis), Spacer(1, 5)])
    if document['records']:
        weights = [2.1 if col['key'] in ('description', 'name', 'contact_name', 'customer_name')
                   else 1.5 if col['key'] in ('document_reference', 'id') else 1 for col in columns]
        table = [[paragraph(col['label'], numeric_heading if col['kind'] in NUMERIC else heading) for col in columns]]
        groups = []
        last_group = None
        for record in document['records']:
            group = record.get('group')
            if group and group != last_group:
                groups.append(len(table))
            last_group = group
            table.append([paragraph(display(value, col['kind']), numeric if col['kind'] in NUMERIC else regular)
                          for value, col in zip(record['values'], columns)])
        detail = LongTable(table, colWidths=[doc.width * weight / sum(weights) for weight in weights],
                           repeatRows=1, splitInRow=1)
        detail.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), PRINT_PALE),
                                    ('GRID', (0, 0), (-1, -1), .35, PRINT_LINE),
                                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                    *[('LINEABOVE', (0, row), (-1, row), .65, PRINT_MUTED) for row in groups]]))
        story.append(detail)
    else:
        story.append(paragraph('No records match these filters.'))

    def footer(canvas, page):
        canvas.saveState()
        canvas.setStrokeColor(PRINT_LINE)
        canvas.line(page.leftMargin, 32, page_size[0] - page.rightMargin, 32)
        canvas.setFont(font, 8)
        canvas.setFillColor(PRINT_MUTED)
        canvas.drawString(page.leftMargin, 20, document['title'])
        canvas.drawCentredString(page_size[0] / 2, 20, f"Issued {document['issued_on']}")
        canvas.drawRightString(page_size[0] - page.rightMargin, 20, f'Page {page.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def write_cell(cell, value, kind='text'):
    if value is None:
        return
    if kind == 'date':
        cell.value = date.fromisoformat(value)
        cell.number_format = 'yyyy-mm-dd'
    elif kind in NUMERIC:
        amount = Decimal(str(value))
        if Decimal(format(amount, '.15g')) == amount:
            cell.value = amount
            if kind == 'money':
                cell.number_format = '#,##0.00#####;(#,##0.00#####)'
            elif amount == amount.to_integral_value():
                cell.number_format = '#,##0;(#,##0)'
            else:
                cell.number_format = '#,##0.#######;(#,##0.#######)'
            return
        # Keep ledger amounts with more precision than Excel can store as exact, visible text.
        write_cell(cell, format(amount, 'f'))
        cell.alignment = Alignment(horizontal='right', vertical='top')
    else:
        cell.value = ILLEGAL_CHARACTERS_RE.sub('', str(value))
        cell.data_type = 's'


def render_xlsx(document, *, logo=None):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Report'
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.orientation = 'landscape' if len(document['columns']) >= 6 else 'portrait'
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.oddFooter.center.text = f"Issued {document['issued_on']}"
    sheet.oddFooter.right.text = 'Page &P'
    width = len(document['columns'])
    next_row = 1
    if logo:
        mark = WorkbookImage(BytesIO(logo))
        scale = min(128 / mark.width, 55 / mark.height)
        mark.width = max(1, round(mark.width * scale))
        mark.height = max(1, round(mark.height * scale))
        sheet.add_image(mark, 'A1')
        sheet.row_dimensions[1].height = 46
        next_row = 2

    def merged(value, size=11, bold=False, color=INK):
        nonlocal next_row
        row = next_row
        next_row += 1
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width)
        cell = sheet.cell(row, 1)
        write_cell(cell, value)
        cell.font = Font(name='Calibri', size=size, bold=bold, color=color)
        cell.alignment = Alignment(vertical='center', wrap_text=True)
        sheet.row_dimensions[row].height = max(size + 7, 31 if len(value) > 75 else 0)
        return row

    merged(document['business'], 12, True, TEAL)
    merged(document['title'], 18, True)
    merged(document['period'])
    for label, value in context_rows(document):
        merged(f'{label}: {value}')
    for notice in document['notices']:
        merged(notice, color=WARNING)
    if document['summary']:
        merged('Summary', bold=True, color=TEAL)
        for line in document['summary']:
            row = sheet.max_row + 1
            if width > 2:
                sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=width - 1)
            label = sheet.cell(row, 1)
            value = sheet.cell(row, width)
            write_cell(label, line['label'])
            write_cell(value, line['value'], line['kind'])
            for cell in sheet[row]:
                cell.fill = PatternFill('solid', fgColor=PALE)
                cell.font = Font(bold=line['emphasis'], color=INK)
        next_row = sheet.max_row + 1
    merged(document['section'], bold=True, color=TEAL)

    header = sheet.max_row + 1
    for index, col in enumerate(document['columns'], 1):
        cell = sheet.cell(header, index)
        write_cell(cell, col['label'])
        cell.fill = PatternFill('solid', fgColor=TEAL)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.alignment = Alignment(wrap_text=True, vertical='center',
                                   horizontal='right' if col['kind'] in NUMERIC else 'left')
        sheet.column_dimensions[get_column_letter(index)].width = (
            42 if col['key'] == 'description' else 31 if col['key'] in (
                'name', 'contact_name', 'customer_name', 'document_reference') else
            max(24 if col['kind'] in NUMERIC else 16, len(col['label']) + 4))
    sheet.row_dimensions[header].height = 25
    last_group = None
    for row, record in enumerate(document['records'], header + 1):
        max_lines = 1
        group = record.get('group')
        top_border = Side(style='thin', color=TEAL) if group and group != last_group else None
        last_group = group
        for index, (value, col) in enumerate(zip(record['values'], document['columns']), 1):
            cell = sheet.cell(row, index)
            write_cell(cell, value, col['kind'])
            if col['kind'] not in NUMERIC:
                cell.alignment = Alignment(wrap_text=True, vertical='top')
                available = int(sheet.column_dimensions[cell.column_letter].width) - 3
                max_lines = max(max_lines, sum(1 + len(line) // available for line in str(value or '').splitlines()))
            if row % 2 == 0:
                cell.fill = PatternFill('solid', fgColor=STRIPE)
            cell.border = Border(top=top_border, bottom=Side(style='hair', color=GRID))
        sheet.row_dimensions[row].height = min(405, 14 * max_lines + 4)
    if document['records']:
        sheet.auto_filter.ref = f'A{header}:{get_column_letter(width)}{sheet.max_row}'
    else:
        next_row = header + 1
        merged('No records match these filters.')
    sheet.freeze_panes = f'A{header + 1}'
    sheet.print_title_rows = f'{header}:{header}'
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
