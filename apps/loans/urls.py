from django.urls import path

from . import views

app_name = "loans"
urlpatterns = [
    path("", views.loan_list, name="list"),
    path("add/", views.loan_add, name="add"),
    path("<int:pk>/", views.loan_detail, name="detail"),
    path("<int:pk>/edit/", views.loan_edit, name="edit"),
    path("<int:pk>/delete/", views.loan_delete, name="delete"),
    path("<int:pk>/pay/", views.loan_pay, name="pay"),
    path("payment/<int:pk>/delete/", views.payment_delete, name="payment_delete"),
]
