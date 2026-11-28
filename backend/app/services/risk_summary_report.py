"""Customer Risk Summary PDF (v1.2). Extends the existing ReportLab report service.

Sections: A. Customer information, B. Prediction results, C. Risk explanations (stored SHAP),
D. Risk improvement suggestions (rule-based), E. Prediction history, F. Actual outcome.
All values come from stored records. Nothing is estimated or invented.
"""
import io
from datetime import datetime, timezone

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from app.models import Prediction
from app.services.report_service import (
    DISCLAIMER, LABELS, LABELS_ENG, MONTHS, PAY_STATUS, RISK_COLOURS, NumberedCanvas, _doc, _fmt, _header, _kv,
    _local, _status_text, _styles, _table,
)

# Plain-English meaning of each input, used to explain the main SHAP contributors.
MEANING = {
    "LIMIT_BAL": "the size of the customer's credit limit",
    "AGE": "the customer's age", "SEX": "the customer's recorded sex", "EDUCATION": "the education level",
    "MARRIAGE": "the marital status",
    **{k: f"whether the {m} payment was on time or late" for k, m in zip(PAY_STATUS, MONTHS)},
    **{f"BILL_AMT{i}": f"the bill amount for {m}" for i, m in enumerate(MONTHS, 1)},
    **{f"PAY_AMT{i}": f"the amount paid for {m}" for i, m in enumerate(MONTHS, 1)},
    "AVG_BILL_AMT": "the average bill over six months", "MAX_BILL_AMT": "the highest bill over six months",
    "TOTAL_PAY_AMT": "the total paid over six months", "NUM_DELAYED_MONTHS": "how many months had a late payment",
    "MAX_REPAY_DELAY": "the longest payment delay", "CREDIT_UTIL_RATIO": "how much of the credit limit the latest bill uses",
    "PAY_TO_BILL_RATIO": "how much of the latest bill was paid", "NONPOSITIVE_BILL": "whether the latest bill was zero or negative",
    "BILL_CHANGE": "the change in bill from August to September", "AVG_CREDIT_UTIL_RATIO": "average use of the credit limit",
    "TOTAL_DELAY_SEVERITY": "the total number of months payments were late", "PAYMENT_CHANGE": "the change in payment from August to September",
}
OUTCOME_LABEL = {"PENDING": "Pending (not yet verified)", "DEFAULTED": "Actually defaulted", "PAID": "Paid successfully"}


def _name(f):
    return LABELS.get(f, LABELS_ENG.get(f, f))


def customer_risk_summary(p: Prediction, history: list[dict], outcome: dict, suggestions: dict,
                          explanation: dict | None, tz: str = "Asia/Kolkata") -> bytes:
    buf = io.BytesIO()
    s = _styles()
    doc = _doc(buf, f"Customer Risk Summary - {p.customer_reference}")
    story = []
    _header(story, s, "Customer Risk Summary")
    story[2] = Paragraph(f"Report generated {_local(datetime.now(timezone.utc), tz)}", s["muted"])
    d, e = p.original_input_data, p.engineered_features
    colour = RISK_COLOURS.get(p.risk_category, "#172033")

    # Headline: probability and risk, prominently displayed.
    label = ParagraphStyle("hl_label", parent=s["muted"], fontSize=8.5, leading=11)
    big = ParagraphStyle("hl_big", parent=s["body"], fontName="Helvetica-Bold", fontSize=22, leading=26)
    mid = ParagraphStyle("hl_mid", parent=s["body"], fontName="Helvetica-Bold", fontSize=14, leading=26)
    headline = Table([[
        [Paragraph("Default probability", label), Paragraph(f"{p.default_probability:.1%}", big)],
        [Paragraph("Risk category", label), Paragraph(f'<font color="{colour}">{p.risk_category}</font>', big)],
        [Paragraph("Predicted outcome", label), Paragraph("Likely to default" if p.predicted_class else "Not likely to default", mid)],
    ]], colWidths=[52 * mm, 52 * mm, 66 * mm])
    headline.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, RISK_COLOURS_HEX(colour)),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 7),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [Spacer(1, 4), headline]

    story += [Paragraph("A. Customer information", s["h2"]), _kv([
        ["Customer ID", p.customer_reference],
        ["Prediction date", _local(p.created_at, tz)],
        ["Credit limit", f"NT$ {d['LIMIT_BAL']:,}"],
        ["Age / sex", f"{d['AGE']} / {_fmt('SEX', d['SEX'])}"],
        ["Education / marital status", f"{_fmt('EDUCATION', d['EDUCATION'])} / {_fmt('MARRIAGE', d['MARRIAGE'])}"],
        ["Latest bill (September)", f"NT$ {d['BILL_AMT1']:,}"],
        ["Total paid (6 months)", f"NT$ {e['TOTAL_PAY_AMT']:,}"],
        ["Months with a late payment", str(e["NUM_DELAYED_MONTHS"])],
    ])]

    story += [Paragraph("B. Prediction results", s["h2"]), _kv([
        ["Default probability", f"{p.default_probability:.2%}"],
        ["Risk category", Paragraph(f'<font color="{colour}"><b>{p.risk_category}</b></font>', s["body"])],
        ["Predicted outcome", "Default (1) - likely to default" if p.predicted_class else "No default (0) - not likely to default"],
        ["Decision threshold used", f"{p.threshold_used:.2f}"],
        ["Model", f"{p.model_version.model_name} v{p.model_version.model_version}" if p.model_version else "-"],
    ])]

    story.append(Paragraph("C. Risk explanations (model)", s["h2"]))
    if explanation and explanation.get("contributions"):
        top = explanation["contributions"][:6]
        rows = [["Input", "Effect on estimate", "What it measures"]] + [
            [Paragraph(_name(c["feature"]), s["body"]), f"{'raises' if c['value'] > 0 else 'lowers'} by {abs(c['value']) * 100:.1f} pts",
             Paragraph(MEANING.get(c["feature"], ""), s["body"])] for c in top]
        story += [Paragraph(f"SHAP contributions from the fitted model, relative to a baseline of {explanation['base_value']:.1%}. "
                            "They describe what the model reacted to, not what causes default.", s["muted"]), Spacer(1, 3),
                  _table(rows, [50 * mm, 42 * mm, 73 * mm])]
    else:
        story.append(Paragraph("No model explanation is available for this record.", s["muted"]))

    section_d = [Paragraph("D. Risk improvement suggestions (rule-based)", s["h2"])]
    if suggestions["suggestions"]:
        rows = [["Observation", "Suggestion", "Based on"]] + [
            [Paragraph(f"<b>{x['title']}</b>", s["body"]), Paragraph(x["text"], s["body"]), Paragraph(x["evidence"], s["body"])]
            for x in suggestions["suggestions"]]
        t = _table(rows, [38 * mm, 62 * mm, 65 * mm])
        t.repeatRows = 1
        section_d.append(t)
    else:
        section_d.append(Paragraph(suggestions["positive_message"], s["body"]))
    section_d += [Spacer(1, 3), Paragraph(suggestions["disclaimer"], s["muted"])]
    story.append(KeepTogether(section_d))

    story.append(Paragraph("E. Prediction history", s["h2"]))
    rows = [["Prediction date", "Probability", "Risk", "Predicted", "Actual outcome"]] + [
        [_local(h["created_at"], tz) + (" (this report)" if h["is_current"] else ""), f"{h['default_probability']:.1%}",
         h["risk_category"], "Default" if h["predicted_class"] else "No default", OUTCOME_LABEL[h["actual_outcome"]]]
        for h in history]
    hist = _table(rows, [55 * mm, 25 * mm, 22 * mm, 25 * mm, 38 * mm])
    hist.repeatRows = 1
    story.append(hist)
    if len(history) == 1:
        story.append(Paragraph("This is the only prediction recorded for this customer reference.", s["muted"]))

    story.append(Paragraph("F. Actual outcome", s["h2"]))
    story.append(KeepTogether([_kv([
        ["Actual outcome", OUTCOME_LABEL[outcome["actual_outcome"]]],
        ["Prediction was", "Not yet verifiable" if outcome["prediction_correct"] is None
         else ("Correct" if outcome["prediction_correct"] else "Incorrect")],
        ["Last updated", _local(outcome["last_updated"], tz) if outcome["last_updated"] else "Never recorded"],
    ]), Spacer(1, 3), Paragraph("Actual outcomes are entered manually by users of this application; they are not "
                                "verified against bank or payment records.", s["muted"])]))

    story += [Spacer(1, 10), Paragraph(f"<b>Disclaimer.</b> {DISCLAIMER}", s["muted"])]
    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()


def RISK_COLOURS_HEX(hex_colour):  # noqa: N802 - small helper kept local to this module
    from reportlab.lib import colors
    return colors.HexColor(hex_colour)
