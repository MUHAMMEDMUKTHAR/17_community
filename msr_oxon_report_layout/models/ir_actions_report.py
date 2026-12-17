import io

from odoo import models
from odoo.tools.misc import file_open
from odoo.tools.pdf import PdfFileReader, PdfFileWriter

BACKGROUND = 'msr_oxon_report_layout/static/src/pdf/background_a4.pdf'
# Marker class that the OXON layout puts on its header
MARKER = 'o_oxon_header'
# Room for the header and footer rules drawn on the background, in millimetres
MARGINS = {
    'data-report-margin-top': 44,
    'data-report-margin-bottom': 22,
    'data-report-header-spacing': 38,
}


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _run_wkhtmltopdf(self, bodies, report_ref=False, header=None, footer=None, landscape=False,
                         specific_paperformat_args=None, set_viewport_size=False):
        oxon = bool(header) and MARKER in str(header) and not landscape
        if oxon:
            specific_paperformat_args = {**MARGINS, **(specific_paperformat_args or {})}
        pdf = super()._run_wkhtmltopdf(
            bodies, report_ref=report_ref, header=header, footer=footer, landscape=landscape,
            specific_paperformat_args=specific_paperformat_args, set_viewport_size=set_viewport_size,
        )
        return self._oxon_add_background(pdf) if oxon else pdf

    def _oxon_add_background(self, pdf):
        """Draw the A4 background (watermark and rules) under every page of ``pdf``."""
        writer = PdfFileWriter()
        with file_open(BACKGROUND, 'rb') as background_file:
            background = PdfFileReader(io.BytesIO(background_file.read())).getPage(0)
            reader = PdfFileReader(io.BytesIO(pdf))
            for number in range(reader.getNumPages()):
                content = reader.getPage(number)
                box = content.mediaBox
                page = writer.addBlankPage(width=box.getWidth(), height=box.getHeight())
                scale = max(
                    float(box.getWidth()) / float(background.mediaBox.getWidth()),
                    float(box.getHeight()) / float(background.mediaBox.getHeight()),
                )
                page.mergeScaledPage(background, scale)
                page.mergePage(content)
                page.compressContentStreams()
            output = io.BytesIO()
            writer.write(output)
        return output.getvalue()
