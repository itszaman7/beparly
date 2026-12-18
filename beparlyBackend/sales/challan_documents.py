"""Sale-time delivery challan, independent of later collections and returns."""
from decimal import Decimal
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .documents import _address, _money, _wrap, shop_address
from .quotation_documents import _font


def amount_in_words(value):
    ones = ('Zero', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight',
            'Nine', 'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen',
            'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen')
    tens = ('', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety')

    def small(number):
        if number >= 1000:
            return f'{small(number // 1000)} Thousand' + (f' {small(number % 1000)}' if number % 1000 else '')
        if number < 20:
            return ones[number]
        if number < 100:
            return tens[number // 10] + (f' {ones[number % 10]}' if number % 10 else '')
        return f'{ones[number // 100]} Hundred' + (f' {small(number % 100)}' if number % 100 else '')

    whole, paisa = divmod(int(Decimal(value) * 100), 100)
    parts = []
    for unit, label in ((10**11, 'Kharab'), (10**9, 'Arab'), (10**7, 'Crore'),
                        (10**5, 'Lakh'), (1000, 'Thousand'), (1, '')):
        count, whole = divmod(whole, unit)
        if count:
            parts.append(f'{small(count)} {label}'.strip())
    result = ' '.join(parts) or 'Zero'
    return f'{result} Taka' + (f' and {small(paisa)} Paisa' if paisa else '') + ' Only'


def render_delivery_challan(sale, paper=None):
    paper = paper or sale.business.invoice_paper or 'A4'
    if paper not in ('A4', 'A5'):
        raise ValueError('Choose A4 or A5 paper for a delivery challan.')
    width, height = A5 if paper == 'A5' else A4
    compact = paper == 'A5'
    margin = (11 if compact else 15) * mm
    left, right = margin, width - margin
    stream = BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(width, height), pageCompression=1)
    pdf.setTitle(f'{sale.challan_number} - Delivery Challan')
    font = _font()
    table_width = right - left
    columns = [left, left + table_width * .09, left + table_width * .58,
               left + table_width * .71, left + table_width * .85, right]
    ink, line = colors.HexColor('#191919'), colors.HexColor('#909090')
    symbol = sale.business.show_currency_symbol
    y = 0

    def draw(value, x, baseline, size=8, align='left'):
        pdf.setFillColor(ink)
        pdf.setFont(font, size)
        {'left': pdf.drawString, 'right': pdf.drawRightString,
         'center': pdf.drawCentredString}[align](x, baseline, str(value), shaping=True)

    def wrapped(value, x, top, available, size=8, step=4.2 * mm):
        for part in _wrap(value, font, size, available):
            draw(part, x, top, size)
            top -= step
        return top

    def table_header():
        nonlocal y
        top = y
        y -= 9 * mm
        pdf.setFillColor(colors.HexColor('#eeeeee'))
        pdf.rect(left, y, table_width, top - y, fill=1, stroke=0)
        for text, a, b in zip(('SL', 'Description of Goods', 'Qty', 'Rate', 'Amount'), columns[:-1], columns[1:]):
            draw(text, (a + b) / 2, y + 3 * mm, 7 if compact else 8, 'center')
        grid(top, y)

    def grid(top, bottom):
        pdf.setStrokeColor(line)
        pdf.setLineWidth(.5)
        for edge in columns:
            pdf.line(edge, top, edge, bottom)
        pdf.line(left, top, right, top)
        pdf.line(left, bottom, right, bottom)

    def new_page(continuation=False):
        nonlocal y
        if continuation:
            pdf.showPage()
        y = height - margin - 4 * mm
        if not continuation:
            draw('DELIVERY CHALLAN', width / 2, y, 15 if compact else 18, 'center')
            y -= 12 * mm
            logo = sale.business.logo
            if logo:
                try:
                    logo.open('rb')
                    try:
                        image = ImageReader(BytesIO(logo.read()))
                    finally:
                        logo.close()
                    pdf.drawImage(image, left, y - 13 * mm, width=20 * mm, height=13 * mm,
                        preserveAspectRatio=True, anchor='c', mask='auto')
                except (OSError, ValueError, NotImplementedError):
                    pass
            name_x = left + (23 * mm if logo else 0)
            name_y = wrapped(sale.business.name, name_x, y, table_width * .55 - (name_x - left), 11)
            for detail in (sale.business.phone, shop_address(sale)):
                if detail:
                    name_y = wrapped(detail, name_x, name_y, table_width * .55 - (name_x - left), 7)
            draw(f'No: {sale.challan_number}', right, y, 9, 'right')
            draw(f'Date: {sale.invoice_date:%d %b %Y}', right, y - 6 * mm, 8, 'right')
            y = min(y - 20 * mm, name_y - 4 * mm)
            pdf.line(left, y, right, y)
            y -= 6 * mm
            draw('Company Name:', left, y, 8)
            y = wrapped(sale.business.name, left + 27 * mm, y, table_width - 28 * mm, 8) - 1 * mm
            draw('Customer Name:', left, y, 8)
            y = wrapped(sale.customer_name_snapshot or 'Walk-in Customer', left + 29 * mm, y,
                        table_width - 30 * mm, 8) - 1 * mm
            for label, value in (('Address:', _address(sale.customer_address_snapshot)),
                                 ('Phone:', sale.customer_phone_snapshot)):
                if value:
                    draw(label, left, y, 8)
                    y = wrapped(value, left + 18 * mm, y, table_width - 19 * mm, 8) - 1 * mm
            y -= 4 * mm
        else:
            y = wrapped(f'{sale.business.name} · {sale.challan_number} (continued)', left, y, table_width, 9)
            y -= 5 * mm
        table_header()

    new_page()
    rows = list(sale.lines.all())
    footer_space = 73 * mm if compact else 80 * mm
    for index, item in enumerate(rows, 1):
        description = item.product_name + (f' / {item.variant_name}' if item.variant_name else '')
        description_lines = _wrap(description, font, 7.5 if compact else 8, columns[2] - columns[1] - 4 * mm)
        quantity_size = 7 if compact else 8
        quantity_lines = _wrap(f'{item.quantity:g} {item.unit_name}', font, quantity_size, columns[3] - columns[2] - 3 * mm)
        row_height = max(10 * mm, (max(len(description_lines), len(quantity_lines)) + 1) * 4.2 * mm)
        if y - row_height < margin + footer_space:
            new_page(True)
        top = y
        y -= row_height
        draw(index, (columns[0] + columns[1]) / 2, top - 5 * mm, 8, 'center')
        wrapped(description, columns[1] + 2 * mm, top - 4 * mm,
                columns[2] - columns[1] - 4 * mm, 7.5 if compact else 8)
        for offset, part in enumerate(quantity_lines):
            draw(part, (columns[2] + columns[3]) / 2, top - (5 + offset * 4.2) * mm, quantity_size, 'center')
        draw(_money(item.unit_price, symbol), columns[4] - 2 * mm, top - 5 * mm, 7 if compact else 8, 'right')
        draw(_money(item.line_total, symbol), right - 2 * mm, top - 5 * mm, 7 if compact else 8, 'right')
        grid(top, y)

    # Leave ruled writing space on short lists, without creating extra pages.
    blank_bottom = max(margin + footer_space, y - (24 if compact else 38) * mm)
    if blank_bottom < y:
        grid(y, blank_bottom)
        y = blank_bottom
    y -= 6 * mm
    totals = [('Subtotal', sale.subtotal)]
    if sale.discount:
        totals.append(('Discount', -sale.discount))
    if sale.delivery_fee:
        totals.append(('Delivery charge', sale.delivery_fee))
    totals.extend((('Total', sale.total), ('Advance', sale.initial_advance),
                   ('Due', sale.total - sale.initial_advance)))
    for label, value in totals:
        draw(label, right - 43 * mm, y, 8)
        draw(_money(value, symbol), right, y, 8, 'right')
        y -= 5 * mm
    y -= 3 * mm
    words = amount_in_words(sale.total)
    draw('Tk in words:', left, y, 8)
    y = wrapped(words, left + 22 * mm, y, table_width - 23 * mm, 8) - 2 * mm
    signature_y = max(margin + 10 * mm, y - 17 * mm)
    signature_half_width = (17 if compact else 23) * mm
    signature_offset = (20 if compact else 27) * mm
    for x, label in ((left + signature_offset, 'Delivered By'),
                     (right - signature_offset, 'Received By')):
        pdf.line(x - signature_half_width, signature_y, x + signature_half_width, signature_y)
        draw(label, x, signature_y - 4 * mm, 7, 'center')
    pdf.save()
    return stream.getvalue()
