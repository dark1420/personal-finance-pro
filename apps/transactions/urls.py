from django.urls import path

from . import views

app_name = "transactions"
urlpatterns = [
    path("", views.transaction_list, name="list"),
    path("add/", views.transaction_add, name="add"),
    path("<int:pk>/edit/", views.transaction_edit, name="edit"),
    path("<int:pk>/delete/", views.transaction_delete, name="delete"),
    path("<int:pk>/receipt/", views.transaction_receipt, name="receipt"),
]
