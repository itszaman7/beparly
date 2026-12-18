"""Sale invoices and receipts, laid out for A4/A5 and 58/80 mm paper."""
from decimal import Decimal
from types import SimpleNamespace
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from .quotation_documents import _font


INK = colors.HexColor('#171717')
MUTED = colors.HexColor('#575757')
LINE = colors.HexColor('#C7C7C7')
PALE = colors.HexColor('#F2F2F2')


def _money(value, symbol=True):
    amount = f'{Decimal(value):,.2f}'
    return f'৳{amount}' if symbol else amount


def _wrap(value, font, size, width):
    lines = []
    for paragraph in str(value or '').splitlines() or ['']:
        current = ''
        for word in paragraph.split():
            if pdfmetrics.stringWidth(word, font, size) > width:
                if current:
                    lines.append(current)
                    current = ''
                fragment = ''
                for char in word:
                    if fragment and pdfmetrics.stringWidth(fragment + char, font, size) > width:
                        lines.append(fragment)
                        fragment = ''
                    fragment += char
                current = fragment
                continue
            candidate = f'{current} {word}'.strip()
            if current and pdfmetrics.stringWidth(candidate, font, size) > width:
                lines.append(current)
                current = word
            else:
                current = candidate
        lines.append(current)
    return lines


def _address(value):
    return ', '.join(str(part) for part in value.values() if part) if isinstance(value, dict) else str(value or '')


def shop_address(sale):
    snapshot = getattr(sale, 'billing_address', None)
    address = snapshot.get('text', '') if isinstance(snapshot, dict) else snapshot
    if address and str(address).strip():
        return str(address).strip()
    location = getattr(sale, 'location', None)
    return (getattr(location, 'address', '') or '').strip() or sale.business.address


def render_sale_document(sale, kind, paper=None):
    service_title = getattr(sale, 'service_title', '')
    if service_title and kind in ('challan', 'label'):
        raise ValueError('Service sales have an invoice and receipt.')
    if kind == 'challan':
        from .challan_documents import render_delivery_challan
        return render_delivery_challan(sale, paper)
    if kind == 'label':
        from .thermal_label import render_thermal_label
        return render_thermal_label(sale)
    font = _font()
    receipt = kind == 'receipt'
    paper = paper or ('80mm' if receipt else 'A4')
    if paper not in (('58mm', '80mm') if receipt else ('A4', 'A5')):
        raise ValueError('Choose a supported paper size for this document.')
    width, height = ((58 if paper == '58mm' else 80) * mm, 220 * mm) if receipt else (A5 if paper == 'A5' else A4)
    margin = (5 if paper == '58mm' else 7) * mm if receipt else (12 if paper == 'A5' else 16) * mm
    left, right = margin, width - margin
    money = lambda value: _money(value, sale.business.show_currency_symbol)
    returned = sum((row.amount for row in sale.returns.all()), Decimal('0'))
    total = sale.total - returned
    due = max(Decimal('0'), total - sale.paid) if service_title else total - sale.paid
    footer = sale.business.invoice_footer_text.strip()
    seller_address = shop_address(sale)
    footer_lines = _wrap(footer, font, 8, right - left) if footer else []
    footer_space = (12 + len(footer_lines) * 4.5) * mm if footer_lines else 0
    bottom_margin = (6 if receipt else 12 if paper == 'A5' else 22) * mm
    if service_title:
        items = [SimpleNamespace(product_name=charge.description, variant_name='', quantity=Decimal('1'),
                                 unit_name='', sku='', unit_price=charge.amount, line_total=charge.amount)
                 for charge in sale.service_charges.all()]
    else:
        items = list(sale.lines.all())
    invoice_totals = (5 + bool(sale.delivery_fee) + bool(returned)) * 7 * mm + 5 * mm

    def receipt_item_layout(item, name, quantity):
        amount = money(item.line_total)
        if service_title:
            return _wrap(name, font, 8.5, right - left), [''], amount
        quantity_width = right - left - pdfmetrics.stringWidth(amount, font, 8.5) - 3 * mm
        return (_wrap(name, font, 8.5, right - left),
                _wrap(f'{quantity} x {money(item.unit_price)}', font, 8, quantity_width), amount)

    if receipt:
        inner_width = right - left
        receipt_title = f'RECEIPT {sale.invoice_number}'
        customer = f'Customer: {sale.customer_name_snapshot or "Walk-in Customer"}'
        header = (17 if sale.business.logo else 0) + 17
        header += 6 * len(_wrap(sale.business.name, font, 12, inner_width))
        header += sum(4 * len(_wrap(detail, font, 8, inner_width))
                      for detail in (sale.business.phone, seller_address) if detail)
        header += 5 * (1 + len(_wrap(receipt_title, font, 9, inner_width)) + len(_wrap(customer, font, 8, inner_width)))
        if service_title:
            header += 5 * len(_wrap(service_title, font, 9, inner_width))
        receipt_rows = []
        for item in items:
            name = item.product_name + (f' / {item.variant_name}' if item.variant_name else '')
            receipt_rows.append(receipt_item_layout(item, name, f'{item.quantity:g} {item.unit_name}'))
        row_height = sum((len(names) + len(quantities)) * 4.5 + 2.5 for names, quantities, _ in receipt_rows)
        totals_height = 6 * (5 + sum(bool(value) for value in (sale.discount, sale.delivery_fee, returned)))
        height = max(90 * mm, min(500 * mm, (header + row_height + totals_height + 9) * mm + footer_space))
    stream = BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(width, height), pageCompression=1)
    pdf.setTitle(f'{sale.invoice_number} - {"Receipt" if receipt else "Invoice"}')
    qty_edge = left + (18 if paper == 'A5' else 22) * mm
    desc_edge = left + (74 if paper == 'A5' else 113) * mm
    price_edge = left + (98 if paper == 'A5' else 142) * mm
    y = height - (9 * mm if receipt else 16 * mm)

    def draw(value, x, baseline, size=9, color=INK, align='left'):
        pdf.setFillColor(color)
        pdf.setFont(font, size)
        {'left': pdf.drawString, 'right': pdf.drawRightString, 'center': pdf.drawCentredString}[align](
            x, baseline, str(value), shaping=True)

    def rule(at=None):
        pdf.setStrokeColor(LINE)
        pdf.setLineWidth(0.6)
        pdf.line(left, y if at is None else at, right, y if at is None else at)

    def heading():
        nonlocal y
        pdf.setFillColor(PALE)
        pdf.rect(left, y - 9 * mm, right - left, 9 * mm, fill=1, stroke=0)
        pdf.setStrokeColor(LINE)
        pdf.rect(left, y - 9 * mm, right - left, 9 * mm, fill=0, stroke=1)
        if service_title:
            pdf.line(price_edge, y, price_edge, y - 9 * mm)
            draw('Description', left + 3 * mm, y - 5.5 * mm, 8, MUTED)
            draw('Amount', right - 3 * mm, y - 5.5 * mm, 7.5, MUTED, 'right')
        else:
            for edge in (qty_edge, desc_edge, price_edge):
                pdf.line(edge, y, edge, y - 9 * mm)
            draw('Quantity', (left + qty_edge) / 2, y - 5.5 * mm, 7.5, MUTED, 'center')
            draw('Description', qty_edge + 3 * mm, y - 5.5 * mm, 8, MUTED)
            draw('Unit price', price_edge - 3 * mm, y - 5.5 * mm, 7.5, MUTED, 'right')
            draw('Line total', right - 3 * mm, y - 5.5 * mm, 7.5, MUTED, 'right')
        y -= 9 * mm

    def ensure(space, table=False):
        nonlocal y
        if y - space >= bottom_margin - 0.01:
            return
        pdf.showPage()
        y = height - (9 if receipt else 16) * mm
        for part in _wrap(f'{sale.business.name} / {sale.invoice_number} - continued', font, 9, right - left):
            draw(part, left, y, 9)
            y -= 5 * mm
        y -= 5 * mm
        if table:
            heading()

    def block(value, x, available, size=8.5):
        nonlocal y
        lines = _wrap(value, font, size, available)
        for part in lines:
            ensure(5 * mm)
            draw(part, x, y, size)
            y -= 5 * mm

    has_logo = False
    if sale.business.logo:
        try:
            sale.business.logo.open('rb')
            try:
                logo = ImageReader(BytesIO(sale.business.logo.read()))
            finally:
                sale.business.logo.close()
            box = (width / 2 - 12 * mm, y - 13 * mm, 24 * mm, 13 * mm) if receipt else (
                left, y - 34 * mm, 22 * mm if paper == 'A5' else 27 * mm, 17 * mm if paper == 'A5' else 20 * mm)
            pdf.drawImage(logo, *box, preserveAspectRatio=True,
                          anchor='c', mask='auto')
            has_logo = True
        except (OSError, ValueError, NotImplementedError):
            pass
    if receipt:
        y -= 17 * mm if has_logo else 0
        for part in _wrap(sale.business.name, font, 12, right - left):
            draw(part, width / 2, y, 12, INK, 'center')
            y -= 6 * mm
        for detail in (sale.business.phone, seller_address):
            if detail:
                for part in _wrap(detail, font, 8, right - left):
                    draw(part, width / 2, y, 8, MUTED, 'center')
                    y -= 4 * mm
        y -= 2 * mm
        rule()
        y -= 6 * mm
        block(receipt_title, left, right - left, 9)
        block(f'Date: {sale.invoice_date:%d %b %Y}', left, right - left, 8)
        block(customer, left, right - left, 8)
        if service_title:
            block(service_title, left, right - left, 9)
    else:
        draw('SERVICE INVOICE' if service_title else 'SALES INVOICE', width / 2, y, 17, INK, 'center')
        y -= 13 * mm
        name_x = left + ((25 if paper == 'A5' else 32) * mm if has_logo else 0)
        name_y = y - 4 * mm
        metadata_x = right - (62 if paper == 'A5' else 69) * mm
        company_width = min((62 if paper == 'A5' else 85) * mm, metadata_x - left - 4 * mm)
        for part in _wrap(sale.business.name, font, 12, company_width - (name_x - left)):
            draw(part, name_x, name_y, 12)
            name_y -= 5 * mm
        for detail in (sale.business.phone, seller_address):
            if detail:
                for part in _wrap(detail, font, 8, company_width - (name_x - left)):
                    draw(part, name_x, name_y, 8, MUTED)
                    name_y -= 4 * mm
        meta_y = y - 4 * mm
        for label, value in (('Date', f'{sale.invoice_date:%d %b %Y}'), ('Invoice no', sale.invoice_number),
                             ('Generated by', 'Admin')):
            draw(label, metadata_x, meta_y, 8, MUTED)
            draw(value, right, meta_y, 8.5, INK, 'right')
            meta_y -= 6 * mm
        y = min(y - 27 * mm, name_y - 5 * mm, meta_y - 3 * mm)
        rule()
        y -= 7 * mm
        draw('SOLD TO', left, y, 8, INK)
        y -= 6 * mm
        for detail in (sale.customer_name_snapshot or 'Walk-in Customer', _address(sale.customer_address_snapshot),
                       sale.customer_phone_snapshot):
            if detail:
                for part in _wrap(detail, font, 8.5, right - left):
                    draw(part, left, y, 8.5, INK if detail == (sale.customer_name_snapshot or 'Walk-in Customer') else MUTED)
                    y -= 5 * mm
        y -= 3 * mm
        shipping = _address(sale.delivery_address)
        if shipping:
            draw('DELIVER TO', left, y, 8, MUTED)
            y -= 5 * mm
            block(shipping, left, right - left)
            y -= 3 * mm
        if service_title:
            block(service_title, left, right - left, 10)
        heading()

    for index, item in enumerate(items, 1):
        name = item.product_name + (f' / {item.variant_name}' if item.variant_name else '')
        quantity = f'{item.quantity:g} {item.unit_name}'
        if receipt:
            lines, quantity_lines, amount = receipt_rows[index - 1]
            ensure(((len(lines) + len(quantity_lines)) * 4.5 + 2.5) * mm)
            for part in lines:
                draw(part, left, y, 8.5)
                y -= 4.5 * mm
            draw(amount, right, y, 8.5, INK, 'right')
            for part in quantity_lines:
                draw(part, left, y, 8, MUTED)
                y -= 4.5 * mm
            y -= 2.5 * mm
        elif service_title:
            lines = _wrap(name, font, 8.5, price_edge - left - 6 * mm)
            row_height = max(11 * mm, (len(lines) * 4.5 + 3) * mm)
            ensure(row_height, table=True)
            top = y
            for offset, part in enumerate(lines):
                draw(part, left + 3 * mm, top - (5 + offset * 4.5) * mm, 8.5)
            draw(money(item.line_total), right - 3 * mm, top - 5 * mm, 8, INK, 'right')
            y = top - row_height
            rule()
            for edge in (left, price_edge, right):
                pdf.line(edge, top, edge, y)
        else:
            description_width = desc_edge - qty_edge - 6 * mm
            lines = _wrap(name, font, 8.5, description_width)
            sku_lines = _wrap(f'SKU: {item.sku}', font, 7.5, description_width) if item.sku else []
            quantity_lines = _wrap(quantity, font, 7.5, qty_edge - left - 4 * mm)
            row_height = max(11 * mm, max(len(lines) + len(sku_lines), len(quantity_lines)) * 4.5 * mm + 3 * mm)
            ensure(row_height, table=True)
            top = y
            for offset, part in enumerate(quantity_lines):
                draw(part, (left + qty_edge) / 2, top - (5 + offset * 4.5) * mm, 7.5, INK, 'center')
            for part in lines:
                draw(part, qty_edge + 3 * mm, y - 4 * mm, 8.5)
                y -= 4.5 * mm
            for part in sku_lines:
                draw(part, qty_edge + 3 * mm, y - 2 * mm, 7.5, MUTED)
                y -= 4.5 * mm
            draw(money(item.unit_price), price_edge - 3 * mm, top - 5 * mm, 8, INK, 'right')
            draw(money(item.line_total), right - 3 * mm, top - 5 * mm, 8, INK, 'right')
            y = top - row_height
            pdf.setStrokeColor(LINE)
            pdf.line(left, y, right, y)
            for edge in (left, qty_edge, desc_edge, price_edge, right):
                pdf.line(edge, top, edge, y)

    if not receipt and not service_title:
        for _ in range(max(0, 7 - len(items))):
            if y - 10 * mm - invoice_totals - footer_space < bottom_margin:
                break
            top = y
            y -= 10 * mm
            pdf.setStrokeColor(LINE)
            pdf.line(left, y, right, y)
            for edge in (left, qty_edge, desc_edge, price_edge, right):
                pdf.line(edge, top, edge, y)

    ensure(totals_height * mm if receipt else invoice_totals)
    if receipt:
        rule()
        y -= 6 * mm
        label_x, amount_x = left, right
    else:
        y -= 5 * mm
        label_x, amount_x = right - 70 * mm, right - 3 * mm

    def total_row(label, value, strong=False):
        nonlocal y
        if not receipt:
            pdf.setFillColor(PALE if strong else colors.white)
            pdf.setStrokeColor(LINE)
            pdf.rect(label_x, y - 2 * mm, right - label_x, 7 * mm, fill=1, stroke=1)
            pdf.line(right - 34 * mm, y - 2 * mm, right - 34 * mm, y + 5 * mm)
        draw(label, label_x + (3 * mm if not receipt else 0), y, 8.5)
        draw(value, amount_x, y, 9 if strong else 8.5, INK, 'right')
        y -= 7 * mm if not receipt else 6 * mm

    total_row('Subtotal', money(sale.subtotal))
    if not receipt or sale.discount:
        total_row('Discount', f'-{money(sale.discount)}')
    if sale.delivery_fee:
        total_row('Delivery', money(sale.delivery_fee))
    if returned:
        total_row('Service credit' if service_title else 'Returned items', f'-{money(returned)}')
    total_row('Grand total', money(total), True)
    total_row('Paid amount', money(sale.paid))
    total_row('Due amount', money(due), due > 0)
    if footer_lines:
        ensure(footer_space)
        y -= 4 * mm
        rule()
        y -= 8 * mm
        for part in footer_lines:
            ensure(4.5 * mm)
            draw(part, left if receipt else width / 2, y, 8, MUTED, 'left' if receipt else 'center')
            y -= 4.5 * mm
    pdf.save()
    return stream.getvalue()
