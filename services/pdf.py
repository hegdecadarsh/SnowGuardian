import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm


def generate_pdf_bytes(score, account: str) -> bytes:
    """Generate PDF and return as bytes for Streamlit download button."""
    buffer = io.BytesIO()
    # Re-use your existing PDF generator, writing to buffer instead of file
    _draw_report(buffer, score, account)
    buffer.seek(0)
    return buffer.read()


def _draw_report(buffer, score, account):
    from reportlab.lib.colors import HexColor
    W, H = A4
    c = canvas.Canvas(buffer, pagesize=A4)

    BG    = HexColor("#0D1117")
    CARD  = HexColor("#161B22")
    BLUE  = HexColor("#58A6FF")
    WHITE = HexColor("#E6EDF3")
    MUTED = HexColor("#8B949E")

    def score_color(s):
        if s >= 70: return HexColor("#39D353")
        if s >= 45: return HexColor("#D29922")
        return HexColor("#F85149")

    c.setFillColor(BG)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    # Header
    c.setFillColor(CARD)
    c.rect(0, H - 50*mm, W, 50*mm, fill=1, stroke=0)
    c.setFillColor(BLUE)
    c.rect(0, H - 1.5*mm, W, 1.5*mm, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(12*mm, H - 16*mm, "SnowGuardian")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 8)
    c.drawString(12*mm, H - 23*mm, "Snowflake Cost & Governance Report")
    c.drawRightString(W - 12*mm, H - 16*mm, account)

    # Score
    col = score_color(score.overall)
    c.setFillColor(col)
    c.setFont("Helvetica-Bold", 60)
    c.drawCentredString(W/2, H - 80*mm, str(score.overall))
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 10)
    c.drawCentredString(W/2, H - 88*mm, "SnowGuardian Score / 100")

    # Savings
    if score.estimated_savings_usd > 0:
        c.setFillColor(HexColor("#1A2F1A"))
        c.roundRect(12*mm, H - 102*mm, W - 24*mm, 10*mm, 3, fill=1, stroke=0)
        c.setFillColor(HexColor("#39D353"))
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(W/2, H - 98*mm,
            f"Estimated Monthly Savings: ${score.estimated_savings_usd:,.0f}")

    # Findings
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(12*mm, H - 115*mm, "Top Findings")
    for i, f in enumerate(score.findings[:5]):
        fy = H - 124*mm - i * 14*mm
        dot_col = HexColor("#F85149") if f["severity"] == "RED" else HexColor("#D29922")
        c.setFillColor(dot_col)
        c.circle(15*mm, fy + 2*mm, 2*mm, fill=1, stroke=0)
        c.setFillColor(WHITE)
        c.setFont("Helvetica", 8)
        c.drawString(20*mm, fy, f["title"])
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 7)
        c.drawString(20*mm, fy - 4*mm, f["impact"])

    # CTA
    c.setFillColor(HexColor("#0F2A45"))
    c.roundRect(12*mm, 14*mm, W - 24*mm, 18*mm, 4, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(W/2, 26*mm, "Weekly monitoring from $199/month")
    c.setFillColor(BLUE)
    c.setFont("Helvetica", 8)
    c.drawCentredString(W/2, 20*mm, "snowguardian.io/upgrade")

    c.save()

