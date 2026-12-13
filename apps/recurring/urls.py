from django.urls import path

from . import views

app_name = "recurring"
urlpatterns = [
    path("", views.recurring_list, name="list"),
    path("add/", views.recurring_add, name="add"),
    path("run/", views.recurring_run, name="run"),
    path("<int:pk>/edit/", views.recurring_edit, name="edit"),
    path("<int:pk>/delete/", views.recurring_delete, name="delete"),
    path("<int:pk>/post/", views.recurring_post, name="post"),
]
