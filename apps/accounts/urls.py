from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("", views.account_list, name="list"),
    path("add/", views.account_add, name="add"),
    path("<int:pk>/edit/", views.account_edit, name="edit"),
    path("<int:pk>/delete/", views.account_delete, name="delete"),
    path("transfer/add/", views.transfer_add, name="transfer_add"),
    path("transfer/<int:pk>/edit/", views.transfer_edit, name="transfer_edit"),
    path("transfer/<int:pk>/delete/", views.transfer_delete, name="transfer_delete"),
]
