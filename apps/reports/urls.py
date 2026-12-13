from django.urls import path

from . import views

app_name = "reports"
urlpatterns = [
    path("", views.reports_index, name="index"),
    path("pdf/month/", views.report_month, name="month"),
    path("export/transactions.csv", views.export_csv, name="csv"),
    path("export/transactions.xlsx", views.export_xlsx, name="xlsx"),
]
