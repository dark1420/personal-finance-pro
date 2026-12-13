from django.urls import path

from . import views

app_name = "budgets"
urlpatterns = [
    path("", views.budget_index, name="index"),
    path("<str:month>/set/", views.budget_set, name="set"),
    path("<str:month>/delete/", views.budget_delete, name="delete"),
    path("<str:month>/limit/add/", views.limit_add, name="limit_add"),
    path("limit/<int:pk>/edit/", views.limit_edit, name="limit_edit"),
    path("limit/<int:pk>/delete/", views.limit_delete, name="limit_delete"),
]
