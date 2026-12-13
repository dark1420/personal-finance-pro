from django.urls import path

from . import views

app_name = "debts"
urlpatterns = [
    path("", views.debt_list, name="list"),
    path("add/", views.debt_add, name="add"),
    path("<int:pk>/", views.debt_detail, name="detail"),
    path("<int:pk>/edit/", views.debt_edit, name="edit"),
    path("<int:pk>/delete/", views.debt_delete, name="delete"),
    path("<int:pk>/pay/", views.debt_pay, name="pay"),
    path("payment/<int:pk>/delete/", views.payment_delete, name="payment_delete"),
]
