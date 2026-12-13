from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("settings/", views.settings_page, name="settings"),
    path("settings/backup-config/", views.settings_backup_config, name="settings_backup_config"),
    path("settings/theme/", views.theme_save, name="theme_save"),
    path("settings/rates/", views.rates_save, name="rates_save"),
    path("settings/rates/fetch/", views.rates_fetch, name="rates_fetch"),
    path("settings/backup/create/", views.backup_create, name="backup_create"),
    path("settings/backup/upload/", views.backup_upload, name="backup_upload"),
    path("settings/backup/<str:name>/restore/", views.backup_restore, name="backup_restore"),
    path("settings/backup/<str:name>/delete/", views.backup_delete, name="backup_delete"),
    path("settings/backup/<str:name>/download/", views.backup_download, name="backup_download"),
    path("settings/data/export/", views.data_export, name="data_export"),
    path("settings/data/import/", views.data_import, name="data_import"),
    path("settings/data/csv/", views.csv_import, name="csv_import"),
    path("settings/salary-config/", views.settings_payday_config, name="settings_payday_config"),
    path("settings/notify-test/", views.notify_test, name="notify_test"),
    path("manifest.webmanifest", views.web_manifest, name="manifest"),
    path("settings/wipe/", views.data_wipe, name="data_wipe"),
]
