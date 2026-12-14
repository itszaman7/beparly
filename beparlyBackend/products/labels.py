"""Product/variant/package barcode labels. Sales-order labels live elsewhere."""
from io import BytesIO
from reportlab.graphics.barcode import code128
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sales.quotation_documents import _font, _wrap


LABEL_PAPERS = {'50x30': (50, 30), '70x40': (70, 40), '2x4': (50.8, 101.6)}


def render_product_labels(product, variant, unit=None, *, paper='50x30', count=1):
    if paper not in LABEL_PAPERS or not 1 <= count <= 100:
        raise ValueError('Choose a valid label paper and quantity.')
    code = (unit.barcode if unit else variant.barcode).strip()
    if not code:
        raise ValueError('Add a barcode to this item before printing labels.')
    width_mm, height_mm = LABEL_PAPERS[paper]
    width, height = width_mm * mm, height_mm * mm
    font = _font()
    stream = BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(width, height), pageCompression=1)
    pdf.setTitle(f'{product.name} - product barcode')
    name = ' '.join((product.name + (f' / {variant.label}' if variant.label else '')).split())
    unit_name = unit.name if unit else variant.base_unit
    price = unit.selling_price if unit and unit.selling_price is not None else variant.retail_price
    barcode = code128.Code128(code, barWidth=0.33 * mm, barHeight=10 * mm, humanReadable=False)
    scale = min(1, (width - 6 * mm) / barcode.width)
    if scale < 0.55:
        raise ValueError('Barcode is too long for this label size. Choose a larger label.')

    detail = ' '.join(unit_name.split()) + (f' · ৳{price:,.2f}' if price is not None else '')
    text_width = width - 6 * mm
    text_top = height - 2 * mm
    barcode_bottom = 6 * mm
    barcode_gap = 1.5 * mm
    text_height = text_top - barcode_bottom - barcode.height - barcode_gap
    title_size, detail_size = 7, 6
    while True:
        title_lines = _wrap(name, font, title_size, text_width)
        detail_lines = _wrap(detail, font, detail_size, text_width)
        title_step, detail_step = title_size * 1.25, detail_size * 1.25
        if len(title_lines) * title_step + len(detail_lines) * detail_step <= text_height:
            break
        title_size *= 0.95
        detail_size *= 0.97

    for _ in range(count):
        y = text_top
        for lines, size, step in ((title_lines, title_size, title_step), (detail_lines, detail_size, detail_step)):
            pdf.setFont(font, size)
            for line in lines:
                pdf.drawCentredString(width / 2, y - size, line, shaping=True)
                y -= step

        barcode_y = min(height - 21 * mm, y - barcode_gap - barcode.height)
        pdf.saveState()
        pdf.translate((width - barcode.width * scale) / 2, barcode_y)
        pdf.scale(scale, 1)
        barcode.drawOn(pdf, 0, 0)
        pdf.restoreState()
        pdf.setFont(font, 6)
        pdf.drawCentredString(width / 2, barcode_y - 3 * mm, code, shaping=True)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()
