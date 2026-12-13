"""Экспорт транзакций в CSV/XLSX и построение PDF-отчётов (reportlab, кириллица через DejaVu)."""
import csv
import io
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings

from apps.core.constants import CURRENCY_SYMBOLS
from apps.core.dateutils import month_end, month_start
from apps.core.services import ZERO, Converter, expense_by_category, period_totals, top_expenses
from apps.core.templatetags.finance import format_money

CSV_HEADERS = ["Дата", "Название", "Тип", "Категория", "Сумма", "Валюта", "Счёт", "Способ оплаты",
               "Комментарий", "Повторяющаяся"]
TYPE_RU = {"income": "Доход", "expense": "Расход", "saving": "Накопление"}
PM_RU = {"cash": "Наличные", "card": "Карта", "bank": "Банковский перевод", "online": "Онлайн-платёж", "other": "Другое"}


def tx_rows(qs):
    for t in qs:
        yield [t.date.isoformat(), t.title, TYPE_RU[t.type], t.category.name, str(t.amount), t.account.currency,
               t.account.name, PM_RU.get(t.payment_method, t.payment_method), t.comment,
               "да" if t.is_recurring else "нет"]


def to_csv(qs) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(CSV_HEADERS)
    w.writerows(tx_rows(qs))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM — Excel корректно откроет кириллицу


def to_xlsx(qs) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Транзакции"
    ws.append(CSV_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="635BFF")
        c.alignment = Alignment(horizontal="center")
    items = list(qs)
    conv = Converter()
    for t in items:
        ws.append([t.date, t.title, TYPE_RU[t.type], t.category.name, float(t.amount), t.account.currency,
                   t.account.name, PM_RU.get(t.payment_method, t.payment_method), t.comment,
                   "да" if t.is_recurring else "нет"])
    for row in ws.iter_rows(min_row=2, min_col=1, max_col=1):
        row[0].number_format = "DD.MM.YYYY"
    for row in ws.iter_rows(min_row=2, min_col=5, max_col=5):
        row[0].number_format = "#,##0.00"
    widths = [12, 32, 10, 22, 16, 8, 22, 20, 36, 14]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    # сводка по категориям в основной валюте
    s2 = wb.create_sheet("По категориям")
    s2.append(["Тип", "Категория", f"Сумма ({conv.base})"])
    agg = {}
    for t in items:
        k = (t.type, t.category.name)
        agg[k] = agg.get(k, ZERO) + conv.to_base(t.amount, t.account.currency)
    for (kind, name), v in sorted(agg.items(), key=lambda kv: (kv[0][0], -kv[1])):
        s2.append([TYPE_RU[kind], name, float(round(v, 2))])
    for c in s2[1]:
        c.font = Font(bold=True)
    s2.column_dimensions["A"].width, s2.column_dimensions["B"].width, s2.column_dimensions["C"].width = 10, 28, 20

    # сводка по месяцам
    s3 = wb.create_sheet("По месяцам")
    s3.append(["Месяц", f"Доходы ({conv.base})", f"Расходы ({conv.base})", "Осталось после расходов",
               f"В накопления ({conv.base})"])
    mon = {}
    for t in items:
        k = t.date.replace(day=1)
        i, e, s = mon.get(k, (ZERO, ZERO, ZERO))
        v = conv.to_base(t.amount, t.account.currency)
        if t.type == "income":
            i += v
        elif t.type == "expense":
            e += v
        else:  # накопление: не расход; возврат из накоплений уменьшает сумму
            s += -v if t.category.is_return else v
        mon[k] = (i, e, s)
    for m in sorted(mon):
        i, e, s = mon[m]
        s3.append([m.strftime("%m.%Y"), float(round(i, 2)), float(round(e, 2)), float(round(i - e, 2)),
                   float(round(s, 2))])
    for c in s3[1]:
        c.font = Font(bold=True)
    for col in "ABCDE":
        s3.column_dimensions[col].width = 22
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------- PDF ----------------------------

_FONT_CACHE = {}


def _fonts():
    if _FONT_CACHE:
        return _FONT_CACHE["r"], _FONT_CACHE["b"]
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    base = Path(settings.BASE_DIR) / "static" / "fonts"
    candidates = [(base / "DejaVuSans.ttf", base / "DejaVuSans-Bold.ttf"),
                  (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
                  (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                   Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))]
    for r, b in candidates:
        if r.exists() and b.exists():
            pdfmetrics.registerFont(TTFont("PF", str(r)))
            pdfmetrics.registerFont(TTFont("PF-Bold", str(b)))
            _FONT_CACHE.update(r="PF", b="PF-Bold")
            return "PF", "PF-Bold"
    raise RuntimeError("Не найден шрифт с поддержкой кириллицы для PDF")


MONTHS_RU = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь",
             "Ноябрь", "Декабрь"]


def _pdf(title: str, subtitle: str, sections: list[dict]) -> bytes:
    """sections: [{'h': заголовок, 'rows': [[...]], 'widths': [...], 'align_right': [col idx], 'kv': bool}]"""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    reg, bold = _fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=title)
    h1 = ParagraphStyle("h1", fontName=bold, fontSize=18, leading=22, textColor=colors.HexColor("#1D2433"))
    sub = ParagraphStyle("sub", fontName=reg, fontSize=9.5, textColor=colors.HexColor("#6B7388"), leading=13)
    h2 = ParagraphStyle("h2", fontName=bold, fontSize=12, leading=16, spaceBefore=10, spaceAfter=4,
                        textColor=colors.HexColor("#635BFF"))
    cell = ParagraphStyle("cell", fontName=reg, fontSize=8.5, leading=11)
    story = [Paragraph(title, h1), Paragraph(subtitle, sub), Spacer(1, 6)]
    for sec in sections:
        story.append(Paragraph(sec["h"], h2))
        rows = sec["rows"]
        if not rows:
            story.append(Paragraph("Нет данных за период.", sub))
            continue
        data = [[Paragraph(str(c), cell) if isinstance(c, str) and len(c) > 28 else c for c in r] for r in rows]
        t = Table(data, colWidths=sec.get("widths"), repeatRows=0 if sec.get("kv") else 1)
        st = [("FONTNAME", (0, 0), (-1, -1), reg), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FB")]),
              ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#E7EAF3")),
              ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        if not sec.get("kv"):
            st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#635BFF")),
                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), bold)]
        for c in sec.get("align_right", []):
            st.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
        if sec.get("bold_last"):
            st.append(("FONTNAME", (0, -1), (-1, -1), bold))
        t.setStyle(TableStyle(st))
        story.append(t)
    doc.build(story)
    return buf.getvalue()


def _summary_rows(conv, start, end):
    t = period_totals(conv, start, end)
    m = lambda v: format_money(v, conv.base)  # noqa: E731
    days = (end - start).days + 1
    rows = [["Доходы", m(t["income"])], ["Расходы", m(t["expense"])],
            ["Осталось после расходов", m(t["net"])],
            ["Отправлено в накопления", m(t["saved"])],
            ["Какая часть доходов осталась", f"{t['savings_rate']:.1f}%" if t["savings_rate"] is not None else "—"],
            ["Расходы от доходов", f"{t['expense_ratio']:.1f}%" if t["expense_ratio"] is not None else "—"],
            ["Средняя трата в день", m(t["expense"] / days)]]
    return rows


def _cat_rows(conv, start, end):
    cats = expense_by_category(conv, start, end)
    rows = [["Категория", "Сумма", "Доля"]] + [[c["name"], format_money(c["amount"], conv.base),
                                                  f"{c['share']:.1f}%"] for c in cats]
    return rows if cats else []


def _top_rows(start, end, conv):
    items = top_expenses(start, end, 10)
    rows = [["Дата", "Название", "Категория", "Сумма"]] + [
        [t.date.strftime("%d.%m.%Y"), t.title, t.category.name, format_money(t.base_amount, conv.base)] for t in items]
    return rows if items else []


def pdf_month(year: int, month: int) -> bytes:
    conv = Converter()
    start = date(year, month, 1)
    end = month_end(start)
    sections = [
        {"h": "Сводка", "rows": _summary_rows(conv, start, end), "widths": [200, 180], "kv": True, "align_right": [1]},
        {"h": "Расходы по категориям", "rows": _cat_rows(conv, start, end), "widths": [200, 120, 60],
         "align_right": [1, 2]},
        {"h": "Самые крупные расходы", "rows": _top_rows(start, end, conv), "widths": [60, 170, 100, 80],
         "align_right": [3]},
    ]
    return _pdf(f"Отчёт за {MONTHS_RU[month - 1].lower()} {year}",
                f"Суммы в основной валюте: {conv.base}. Курсы — сохранённые в приложении.", sections)
