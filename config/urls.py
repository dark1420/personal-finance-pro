from django.urls import include, path

urlpatterns = [
    path("", include("apps.core.urls")),
    path("transactions/", include("apps.transactions.urls")),
    path("categories/", include("apps.categories.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("budget/", include("apps.budgets.urls")),
    path("goals/", include("apps.goals.urls")),
    path("analytics/", include("apps.analytics.urls")),
    path("recurring/", include("apps.recurring.urls")),
    path("reports/", include("apps.reports.urls")),
    path("loans/", include("apps.loans.urls")),
    path("debts/", include("apps.debts.urls")),
    path("auth/", include("apps.users.urls")),
]
