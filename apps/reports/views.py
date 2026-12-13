from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.transactions.filters import filter_transactions

from . import exports


def reports_index(request):
    today = timezone.localdate()
    years = list(range(today.year - 5, today.year + 1))[::-1]
    return render(request, "reports/index.html", {
        "months": [(i + 1, n) for i, n in enumerate(exports.MONTHS_RU)], "years": years,
        "cur_month": today.month, "cur_year": today.year, "month_start": today.replace(day=1)})


def _pdf_response(request, data: bytes, name: str):
    resp = HttpResponse(data, content_type="application/pdf")
    disp = "inline" if request.GET.get("inline") else "attachment"
    resp["Content-Disposition"] = f'{disp}; filename="{name}"'
    return resp


def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def report_month(request):
    today = timezone.localdate()
    y, m = _int(request.GET.get("year"), today.year), min(12, max(1, _int(request.GET.get("month"), today.month)))
    return _pdf_response(request, exports.pdf_month(y, m), f"report_{y}-{m:02d}.pdf")


def export_csv(request):
    data = exports.to_csv(filter_transactions(request.GET))
    resp = HttpResponse(data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="transactions_{timezone.localdate()}.csv"'
    return resp


def export_xlsx(request):
    data = exports.to_xlsx(filter_transactions(request.GET))
    resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="transactions_{timezone.localdate()}.xlsx"'
    return resp
