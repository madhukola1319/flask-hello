# PDF invoices for paid orders, made with fpdf2 (pip install fpdf2): a
# small library, all Python, that draws text, lines and tables on PDF pages.
#
#   pdf_bytes = invoice_pdf(order)
#
# The page is A4, measured in millimetres from the top-left corner.
#
# Text: fpdf2's built-in fonts (Helvetica) know only Western European
# letters (the "Latin-1" set, which includes £ and é). Other characters,
# such as curly quotes or a long dash in a book title, are swapped for
# plain ones so the PDF never fails.

from fpdf import FPDF
from fpdf.fonts import FontFace

SHOP_NAME = "Flask Hello Shop"
TEAL = (15, 115, 128)          # the website's teal, #0f7380
GREY = (90, 90, 90)

PLAIN = {"‘": "'", "’": "'", "“": '"', "”": '"',
         "–": "-", "—": "-", "…": "...", " ": " "}


def latin1(text):
    """Text the built-in fonts can draw: curly quotes and dashes made
    plain, and anything else unknown replaced with "?"."""
    text = "".join(PLAIN.get(ch, ch) for ch in str(text))
    return text.encode("latin-1", "replace").decode("latin-1")


def pounds(amount):
    return f"£{amount:,.2f}"


def invoice_number(order):
    return f"INV-{order.id:06d}"          # order 7 -> INV-000007


class InvoicePDF(FPDF):
    def footer(self):
        # fpdf2 calls this at the bottom of every page.
        self.set_y(-15)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*GREY)
        self.cell(0, 5, latin1(f"{SHOP_NAME} - a demo shop for learning. "
                               f"Page {self.page_no()} of {{nb}}"), align="C")


def invoice_pdf(order):
    """The invoice for a paid order, as the bytes of a PDF file."""
    pdf = InvoicePDF(format="A4")
    pdf.set_title(f"Invoice {invoice_number(order)}")
    pdf.set_author(SHOP_NAME)
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=22)
    pdf.add_page()

    # --- Heading: the shop on the left, "INVOICE" on the right ---
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*TEAL)
    pdf.cell(0, 10, SHOP_NAME)
    pdf.set_x(18)
    pdf.cell(0, 10, "INVOICE", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*TEAL)
    pdf.set_line_width(0.6)
    pdf.line(18, pdf.get_y() + 1, 192, pdf.get_y() + 1)
    pdf.ln(6)

    # --- Who it's for (left) and the invoice details (right) ---
    top = pdf.get_y()
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(90, 6, "Bill to", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.multi_cell(90, 5, latin1("\n".join([order.ship_name, order.ship_address,
                                             order.ship_postcode, order.email])),
                   new_x="LMARGIN", new_y="NEXT")
    left_bottom = pdf.get_y()

    details = [("Invoice number", invoice_number(order)),
               ("Invoice date", order.paid_at.strftime("%d %b %Y")),
               ("Order number", f"#{order.id}"),
               ("Order date", order.placed_at.strftime("%d %b %Y")),
               ("Payment", "Card (Stripe test mode)")]
    pdf.set_y(top)
    for label, value in details:
        pdf.set_x(112)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(35, 6, label)
        pdf.set_font("Helvetica", size=10)
        pdf.cell(45, 6, latin1(value), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(left_bottom, pdf.get_y()) + 8)

    # --- The items: long titles wrap onto more lines ---
    pdf.set_font("Helvetica", size=10)
    pdf.set_draw_color(200, 200, 200)
    pdf.set_line_width(0.2)
    heading = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=TEAL)
    with pdf.table(col_widths=(100, 26, 18, 30), text_align=("LEFT", "RIGHT", "CENTER", "RIGHT"),
                   headings_style=heading, line_height=6, padding=1.5,
                   borders_layout="HORIZONTAL_LINES") as table:
        table.row(["Item", "Unit price", "Qty", "Amount"])
        for item in order.items:
            table.row([latin1(item.title), pounds(item.unit_price),
                       str(item.quantity), pounds(item.line_total)])

    # --- The total, under the Amount column ---
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(144, 8, "Total paid", align="R")
    pdf.cell(30, 8, pounds(order.total), align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=9)
    pdf.set_text_color(*GREY)
    pdf.cell(0, 5, latin1(f"Paid in full on {order.paid_at.strftime('%d %b %Y at %H:%M')}. "
                          "No VAT charged."), align="R", new_x="LMARGIN", new_y="NEXT")

    # --- A clear note that this is a demo ---
    pdf.ln(10)
    pdf.set_text_color(0, 0, 0)
    pdf.set_fill_color(242, 247, 248)
    pdf.set_font("Helvetica", size=9)
    pdf.multi_cell(0, 5, latin1(
        "This is a demo invoice from a learning project. The payment was made "
        "in Stripe's test mode, so no real money was taken and no goods will "
        "be sent."), fill=True, padding=3)

    return bytes(pdf.output())
