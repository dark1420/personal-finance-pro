"""Тесты новых возможностей: накопления, расчёт до зарплаты, кредиты, долги, автоотложение, чеки,
копии вне проекта, уведомления, простой режим."""
import json
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Account
from apps.categories.models import Category
from apps.core import backup, notify, payday
from apps.core.forms import BackupSettingsForm, MoneyInput, PaydaySettingsForm
from apps.core.models import AppSettings
from apps.core.services import (Converter, account_balances, balance_history, period_totals, savings_net,
                                total_balance)
from apps.core.tests import TMP, Base, Fixtures
from apps.debts.forms import DebtPaymentForm
from apps.debts.models import Debt, DebtPayment
from apps.goals.models import Goal, GoalContribution
from apps.loans.forms import LoanPaymentForm
from apps.loans.models import Loan, LoanPayment
from apps.recurring.models import RecurringPayment
from apps.transactions.forms import TransactionForm
from apps.transactions.models import Transaction

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def full_mode():
    AppSettings.objects.filter(pk=1).update(simple_mode=False)


class SavingTypeTests(Base):
    """«Накопление»: деньги уходят со счёта, но это не расход."""

    def setUp(self):
        super().setUp()
        self.sav = Category.objects.get(name="Брату на накопление")
        self.back = Category.objects.get(name="Возврат из накоплений")

    def saving(self, amount, d=date(2026, 5, 10), cat=None, acc=None):
        return Transaction.objects.create(title="Брату", amount=D(amount), type="saving", category=cat or self.sav,
                                          date=d, account=acc or self.uzs)

    def test_default_saving_categories_exist(self):
        self.assertEqual(self.sav.type, "saving")
        self.assertTrue(self.back.is_return)
        self.assertFalse(self.sav.is_return)

    def test_saving_reduces_balance_but_not_expense(self):
        self.tx("income", 5000, date(2026, 5, 1))
        self.saving(2000)
        conv = Converter("UZS")
        bal = {r["account"].id: r["balance"] for r in account_balances(conv)}
        self.assertEqual(bal[self.uzs.id], D(1000 + 5000 - 2000))
        t = period_totals(conv, date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual(t["expense"], 0)
        self.assertEqual(t["net"], 5000)
        self.assertEqual(t["saved"], 2000)

    def test_return_from_savings_adds_back(self):
        self.saving(2000)
        self.saving(500, cat=self.back, d=date(2026, 5, 20))
        conv = Converter("UZS")
        self.assertEqual(savings_net(conv), 1500)
        bal = {r["account"].id: r["balance"] for r in account_balances(conv)}
        self.assertEqual(bal[self.uzs.id], D(1000 - 2000 + 500))

    def test_signed_amount(self):
        self.assertEqual(self.saving(100).signed_amount, -100)
        self.assertEqual(self.saving(100, cat=self.back).signed_amount, 100)

    def test_balance_history_matches_current_with_savings(self):
        today = timezone.localdate()
        self.tx("income", 5000, today)
        self.saving(1200, d=today)
        conv = Converter("UZS")
        hist = balance_history(conv, today, 3)
        self.assertEqual(hist[-1]["balance"], total_balance(conv))
        # в прошлом месяце было меньше на (доход минус накопления) этого месяца
        self.assertEqual(hist[-2]["balance"], total_balance(conv) - (5000 - 1200))

    def test_form_requires_matching_category_type(self):
        data = {"type": "saving", "title": "Брату", "amount": "1 000 000", "date": "2026-05-01",
                "category": self.sav.pk, "account": self.uzs.pk}
        form = TransactionForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().type, "saving")
        bad = TransactionForm({**data, "category": self.exp.pk})
        self.assertFalse(bad.is_valid())

    def test_filter_and_list_page(self):
        self.saving(700)
        self.tx("expense", 10, date(2026, 5, 2))
        r = self.client.get(reverse("transactions:list") + "?type=saving")
        self.assertContains(r, "Брату")
        self.assertEqual(r.context["total_count"], 1)
        self.assertEqual(r.context["saved"], 700)

    def test_exports_include_saving(self):
        from apps.reports.exports import pdf_month, to_csv, to_xlsx
        self.saving(700)
        qs = Transaction.objects.select_related("category", "account")
        self.assertIn("Накопление", to_csv(qs).decode("utf-8-sig"))
        self.assertTrue(to_xlsx(qs).startswith(b"PK"))
        self.assertTrue(pdf_month(2026, 5).startswith(b"%PDF"))

    def test_csv_import_saving(self):
        from apps.reports.exports import to_csv
        from apps.reports.imports import import_csv
        self.saving(700)
        data = to_csv(Transaction.objects.select_related("category", "account"))
        Transaction.objects.all().delete()
        n, errors = import_csv(data)
        self.assertEqual((n, errors), (1, []))
        self.assertEqual(Transaction.objects.get().type, "saving")

    def test_category_form_return_only_for_saving(self):
        from apps.categories.forms import CategoryForm
        base = {"name": "X", "type": "expense", "icon": "tag", "color": "#112233", "is_return": "on",
                "is_active": "on"}
        self.assertFalse(CategoryForm(base).is_valid())
        self.assertTrue(CategoryForm({**base, "type": "saving"}).is_valid())

    def test_recurring_saving_not_counted_as_expense(self):
        RecurringPayment.objects.create(title="Брату", amount=D(100000), type="saving", category=self.sav,
                                        account=self.uzs, next_date=date.today() + timedelta(days=3), anchor_day=1)
        r = self.client.get(reverse("recurring:list"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["monthly_out"], 0)
        self.assertEqual(r.context["monthly_save"], 100000)

    def test_dashboard_shows_savings(self):
        self.saving(900, d=timezone.localdate())
        r = self.client.get(reverse("core:dashboard"))
        self.assertEqual(r.context["cards"]["saved_total"], 900)
        self.assertEqual(r.context["cards"]["expense"], 0)


class PaydayTests(Base):
    def setUp(self):
        super().setUp()
        self.usd.delete()
        self.uzs.initial_balance = D(1_000_000)
        self.uzs.save()

    def s(self, **kw):
        AppSettings.objects.filter(pk=1).update(**kw)
        return AppSettings.get()

    def test_next_and_last_pay_dates(self):
        s = self.s(salary_day=5)
        self.assertEqual(payday.next_pay_date(date(2026, 11, 29), s), date(2026, 12, 5))
        self.assertEqual(payday.last_pay_date(date(2026, 11, 29), s), date(2026, 11, 5))
        self.assertEqual(payday.next_pay_date(date(2026, 11, 5), s), date(2026, 12, 5))  # в день зарплаты ждём следующую
        s = self.s(salary_day=31)
        self.assertEqual(payday.next_pay_date(date(2026, 2, 10), s), date(2026, 2, 28))  # короткий месяц
        s = self.s(salary_day=30, advance_day=15)
        self.assertEqual(payday.next_pay_date(date(2026, 11, 29), s), date(2026, 11, 30))
        self.assertEqual(payday.next_pay_date(date(2026, 11, 10), s), date(2026, 11, 15))

    def test_none_without_salary_day(self):
        self.assertIsNone(payday.payday_status(date(2026, 11, 29), Converter("UZS"), self.s(salary_day=None)))

    def test_per_day_with_obligations_and_goals(self):
        today = date(2026, 11, 20)
        s = self.s(salary_day=30, payday_exclude_goals=True)
        RecurringPayment.objects.create(title="Аренда", amount=D(300_000), type="expense", category=self.exp,
                                        account=self.uzs, next_date=date(2026, 11, 25), anchor_day=25)
        RecurringPayment.objects.create(title="Позже", amount=D(999_000), type="expense", category=self.exp,
                                        account=self.uzs, next_date=date(2026, 12, 3), anchor_day=3)
        g = Goal.objects.create(name="Отпуск", target_amount=5_000_000)
        GoalContribution.objects.create(goal=g, amount=D(200_000), date=today)
        st = payday.payday_status(today, Converter("UZS"), s)
        self.assertEqual(st["days_left"], 10)
        self.assertEqual(st["obligations"], 300_000)  # только платёж до зарплаты
        self.assertEqual(st["goals_saved"], 200_000)
        self.assertEqual(st["available"], 1_000_000 - 200_000 - 300_000)
        self.assertEqual(st["per_day"], D(50_000))
        s = self.s(payday_exclude_goals=False)
        self.assertEqual(payday.payday_status(today, Converter("UZS"), s)["available"], 700_000)

    def test_loans_and_debts_are_obligations(self):
        today = date(2026, 11, 20)
        s = self.s(salary_day=30)
        Loan.objects.create(name="Кредит", total_amount=D(1_200_000), monthly_payment=D(100_000),
                            first_payment_date=date(2026, 11, 25))
        Debt.objects.create(person="Али", direction="i_owe", amount=D(50_000), date=date(2026, 10, 1),
                            due_date=date(2026, 11, 28))
        Debt.objects.create(person="Вали", direction="owe_me", amount=D(70_000), date=date(2026, 10, 1),
                            due_date=date(2026, 11, 28))  # мне должны: не обязательство
        st = payday.payday_status(today, Converter("UZS"), s)
        self.assertEqual(st["obligations"], 150_000)
        self.assertEqual({i["title"] for i in st["items"]}, {"Кредит", "Долг: Али"})

    def test_level_danger_when_not_enough(self):
        today = date(2026, 11, 20)
        s = self.s(salary_day=30)
        RecurringPayment.objects.create(title="Большой", amount=D(2_000_000), type="expense", category=self.exp,
                                        account=self.uzs, next_date=date(2026, 11, 22), anchor_day=22)
        st = payday.payday_status(today, Converter("UZS"), s)
        self.assertEqual(st["level"], "danger")
        self.assertEqual(st["per_day"], 0)

    def test_saving_does_not_count_as_available(self):
        today = date(2026, 11, 20)
        s = self.s(salary_day=30, payday_exclude_goals=False)
        cat = Category.objects.get(name="Брату на накопление")
        Transaction.objects.create(title="Брату", amount=D(400_000), type="saving", category=cat, date=today,
                                   account=self.uzs)
        st = payday.payday_status(today, Converter("UZS"), s)
        self.assertEqual(st["balance"], 600_000)  # деньги у брата уже не на счёте

    def test_cushion_months(self):
        today = date(2026, 11, 20)
        for m in (8, 9, 10):
            self.tx("expense", 250_000, date(2026, m, 5))
        c = payday.cushion(today, Converter("UZS"))
        self.assertEqual(c["avg"], 250_000)
        self.assertEqual(c["balance"], 1_000_000 - 750_000)
        self.assertEqual(c["months"], 1)
        self.assertIsNone(payday.cushion(date(2026, 3, 1), Converter("UZS")))

    def test_dashboard_renders_with_and_without_salary_day(self):
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, "Указать день зарплаты")
        self.s(salary_day=(timezone.localdate() + timedelta(days=9)).day)
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, "можно тратить в день")
        self.assertIsNotNone(r.context["payday"])

    def test_settings_form_validation(self):
        goal = Goal.objects.create(name="Г", target_amount=100)
        self.assertFalse(PaydaySettingsForm({"auto_save_percent": 10}).is_valid())  # цель не выбрана
        self.assertFalse(PaydaySettingsForm({"salary_day": 40}).is_valid())
        self.assertFalse(PaydaySettingsForm({"salary_day": 5, "advance_day": 5}).is_valid())
        self.assertFalse(PaydaySettingsForm({"advance_day": 20}).is_valid())  # аванс без зарплаты
        form = PaydaySettingsForm({"salary_day": 5, "advance_day": 20, "auto_save_percent": 10,
                                   "auto_save_goal": goal.pk, "payday_exclude_goals": "on"},
                                  instance=AppSettings.get())
        self.assertTrue(form.is_valid(), form.errors)

    def test_settings_view_saves(self):
        r = self.client.post(reverse("core:settings_payday_config"), {"salary_day": 7})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(AppSettings.get().salary_day, 7)


class LoanTests(Base):
    def loan(self, **kw):
        data = dict(name="Машина", total_amount=D(1200), monthly_payment=D(100), first_payment_date=date(2026, 1, 10))
        data.update(kw)
        return Loan.objects.create(**data)

    def test_progress_and_dates(self):
        loan = self.loan()
        self.assertEqual((loan.paid, loan.remaining, loan.percent), (0, 1200, 0))
        self.assertEqual(loan.next_due, date(2026, 1, 10))
        self.assertEqual(loan.payments_left, 12)
        self.assertEqual(loan.close_date, date(2026, 12, 10))
        for i in range(3):
            LoanPayment.objects.create(loan=loan, amount=D(100), date=date(2026, 1 + i, 10))
        loan = Loan.objects.get(pk=loan.pk)
        self.assertEqual((loan.paid, loan.remaining, loan.percent), (300, 900, 25))
        self.assertEqual(loan.next_due, date(2026, 4, 10))
        self.assertEqual(loan.payments_left, 9)
        self.assertEqual(loan.close_date, date(2026, 12, 10))

    def test_already_paid_and_partial_payment(self):
        loan = self.loan(already_paid=D(250))
        self.assertEqual(loan.periods_paid, 2)
        self.assertEqual(loan.next_due, date(2026, 3, 10))
        self.assertEqual(loan.next_amount, 50)  # на 50 ещё не доплачен третий платёж
        self.assertEqual(loan.payments_left, 10)

    def test_closed_loan(self):
        loan = self.loan(total_amount=D(100), already_paid=D(100))
        self.assertTrue(loan.is_closed)
        self.assertIsNone(loan.next_due)
        self.assertEqual(loan.next_amount, 0)
        self.assertEqual(loan.dues_before(date(2030, 1, 1)), [])

    def test_last_payment_is_smaller(self):
        loan = self.loan(total_amount=D(250), already_paid=D(200))
        self.assertEqual(loan.next_amount, 50)
        self.assertEqual(loan.payments_left, 1)

    def test_dues_before(self):
        loan = self.loan(first_payment_date=date(2026, 11, 25))
        dues = loan.dues_before(date(2027, 1, 30))
        self.assertEqual([d for d, _ in dues], [date(2026, 11, 25), date(2026, 12, 25), date(2027, 1, 25)])
        self.assertTrue(all(a == 100 for _, a in dues))

    def test_overdue(self):
        self.assertTrue(self.loan(first_payment_date=date.today() - timedelta(days=3)).is_overdue)
        self.assertFalse(self.loan(first_payment_date=date.today() + timedelta(days=3)).is_overdue)

    def test_payment_form_creates_expense_and_links(self):
        loan = self.loan(name="Телефон в рассрочку")
        form = LoanPaymentForm({"amount": "100", "date": "2026-02-10", "record_expense": "on"}, loan=loan)
        self.assertTrue(form.is_valid(), form.errors)
        pay = form.save()
        tx = pay.transaction
        self.assertEqual((tx.type, tx.amount, tx.category.name), ("expense", 100, "Кредиты и рассрочки"))
        self.assertEqual(Loan.objects.get(pk=loan.pk).paid, 100)

    def test_payment_without_expense(self):
        loan = self.loan()
        form = LoanPaymentForm({"amount": "100", "date": "2026-02-10"}, loan=loan)
        self.assertTrue(form.is_valid())
        self.assertIsNone(form.save().transaction)
        self.assertFalse(Transaction.objects.exists())

    def test_payment_more_than_remaining_rejected(self):
        loan = self.loan(total_amount=D(150))
        self.assertFalse(LoanPaymentForm({"amount": "151", "date": "2026-02-10"}, loan=loan).is_valid())

    def test_views_and_delete_payment_removes_expense(self):
        loan = self.loan()
        self.assertEqual(self.client.get(reverse("loans:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("loans:add"), **AJAX).status_code, 200)
        self.assertEqual(self.client.get(reverse("loans:detail", args=[loan.pk])).status_code, 200)
        r = self.client.post(reverse("loans:pay", args=[loan.pk]),
                             {"amount": "100", "date": "2026-02-10", "record_expense": "on"}, **AJAX)
        self.assertEqual(r.json(), {"ok": True})
        pay = LoanPayment.objects.get()
        self.assertTrue(Transaction.objects.filter(pk=pay.transaction_id).exists())
        r = self.client.post(reverse("loans:payment_delete", args=[pay.pk]), **AJAX)
        self.assertTrue(r.json()["ok"])
        self.assertFalse(Transaction.objects.exists())

    def test_create_via_view_validates(self):
        r = self.client.post(reverse("loans:add"), {"name": "К", "kind": "credit", "total_amount": "100",
                                                   "monthly_payment": "500", "first_payment_date": "2026-01-01",
                                                   "already_paid": "0"}, **AJAX)
        self.assertEqual(r.status_code, 422)  # платёж больше всей суммы


class DebtTests(Base):
    def debt(self, **kw):
        data = dict(person="Али", direction="owe_me", amount=D(1000), date=date(2026, 5, 1))
        data.update(kw)
        return Debt.objects.create(**data)

    def test_remaining_and_close(self):
        d = self.debt()
        DebtPayment.objects.create(debt=d, amount=D(400), date=date(2026, 5, 5))
        d = Debt.objects.get(pk=d.pk)
        self.assertEqual((d.paid, d.remaining, d.percent, d.is_closed), (400, 600, 40, False))
        DebtPayment.objects.create(debt=d, amount=D(600), date=date(2026, 5, 6))
        self.assertTrue(Debt.objects.get(pk=d.pk).is_closed)

    def test_overdue_and_days_left(self):
        self.assertTrue(self.debt(due_date=date.today() - timedelta(days=1)).is_overdue)
        d = self.debt(due_date=date.today() + timedelta(days=5))
        self.assertEqual((d.is_overdue, d.days_left), (False, 5))

    def test_payment_form_limit(self):
        d = self.debt()
        self.assertFalse(DebtPaymentForm({"amount": "1001", "date": "2026-05-02"}, debt=d).is_valid())
        form = DebtPaymentForm({"amount": "1000", "date": "2026-05-02"}, debt=d)
        self.assertTrue(form.is_valid())
        form.save()
        self.assertTrue(Debt.objects.get(pk=d.pk).is_closed)

    def test_debt_does_not_change_balance(self):
        before = total_balance(Converter("UZS"))
        self.debt()
        self.assertEqual(total_balance(Converter("UZS")), before)

    def test_views(self):
        d = self.debt()
        self.assertEqual(self.client.get(reverse("debts:list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("debts:detail", args=[d.pk])).status_code, 200)
        r = self.client.post(reverse("debts:add"), {"direction": "i_owe", "person": "Вали", "amount": "5 000",
                                                   "date": "2026-05-01"}, **AJAX)
        self.assertEqual(r.json(), {"ok": True})
        self.assertEqual(Debt.objects.get(person="Вали").amount, 5000)
        bad = self.client.post(reverse("debts:add"), {"direction": "i_owe", "person": "Х", "amount": "5",
                                                     "date": "2026-05-10", "due_date": "2026-05-01"}, **AJAX)
        self.assertEqual(bad.status_code, 422)


class AutoSaveTests(Base):
    def setUp(self):
        super().setUp()
        self.goal = Goal.objects.create(name="Подушка", target_amount=D(10_000_000), currency="UZS")
        AppSettings.objects.filter(pk=1).update(auto_save_percent=10, auto_save_goal=self.goal)

    def salary(self, amount=1000, title="Зарплата"):
        data = {"type": "income", "title": title, "amount": str(amount), "date": "2026-05-05",
                "category": self.inc.pk, "account": self.uzs.pk}
        form = TransactionForm(data)
        self.assertTrue(form.is_valid(), form.errors)
        return form.save()

    def test_contribution_created_updated_and_removed(self):
        tx = self.salary(1000)
        c = GoalContribution.objects.get(source_tx=tx)
        self.assertEqual((c.goal, c.amount), (self.goal, 100))
        form = TransactionForm({"type": "income", "title": "Зарплата", "amount": "2000", "date": "2026-05-05",
                                "category": self.inc.pk, "account": self.uzs.pk}, instance=tx)
        self.assertTrue(form.is_valid())
        form.save()
        self.assertEqual(GoalContribution.objects.get(source_tx=tx).amount, 200)
        tx.delete()
        self.assertFalse(GoalContribution.objects.exists())

    def test_other_categories_and_expenses_not_saved(self):
        other = Category.objects.get(name="Подарки")
        form = TransactionForm({"type": "income", "title": "Подарок", "amount": "500", "date": "2026-05-05",
                                "category": other.pk, "account": self.uzs.pk})
        self.assertTrue(form.is_valid())
        form.save()
        self.tx("expense", 100, date(2026, 5, 6))
        self.assertFalse(GoalContribution.objects.exists())

    def test_zero_percent_disables(self):
        AppSettings.objects.filter(pk=1).update(auto_save_percent=0)
        self.salary()
        self.assertFalse(GoalContribution.objects.exists())

    def test_recurring_salary_also_saves(self):
        rp = RecurringPayment.objects.create(title="Зарплата", amount=D(3000), type="income", category=self.inc,
                                             account=self.uzs, next_date=date(2026, 5, 5), anchor_day=5)
        tx = rp.post_one()
        self.assertEqual(GoalContribution.objects.get(source_tx=tx).amount, 300)

    def test_editing_old_transaction_does_not_backfill(self):
        AppSettings.objects.filter(pk=1).update(auto_save_percent=0)
        tx = self.salary()
        AppSettings.objects.filter(pk=1).update(auto_save_percent=10)
        form = TransactionForm({"type": "income", "title": "Зарплата", "amount": "1500", "date": "2026-05-05",
                                "category": self.inc.pk, "account": self.uzs.pk}, instance=tx)
        self.assertTrue(form.is_valid())
        form.save()
        self.assertFalse(GoalContribution.objects.exists())

    def test_goal_currency_conversion(self):
        usd_goal = Goal.objects.create(name="USD", target_amount=D(1000), currency="USD")
        AppSettings.objects.filter(pk=1).update(auto_save_goal=usd_goal)
        self.salary(1_000_000)  # 10% = 100000 сум = 10 USD по курсу 10000
        self.assertEqual(GoalContribution.objects.get().amount, D("10.00"))


class NotifyTests(Base):
    def test_collect_lines(self):
        today = timezone.localdate()
        RecurringPayment.objects.create(title="Интернет", amount=D(100), type="expense", category=self.exp,
                                        account=self.uzs, next_date=today, anchor_day=today.day)
        RecurringPayment.objects.create(title="Зарплата", amount=D(100), type="income", category=self.inc,
                                        account=self.uzs, next_date=today, anchor_day=today.day)
        RecurringPayment.objects.create(title="Далеко", amount=D(100), type="expense", category=self.exp,
                                        account=self.uzs, next_date=today + timedelta(days=9), anchor_day=1)
        Loan.objects.create(name="Кредит", total_amount=D(1000), monthly_payment=D(100),
                            first_payment_date=today + timedelta(days=1))
        Debt.objects.create(person="Али", direction="i_owe", amount=D(10), date=today, due_date=today)
        lines = notify.collect(today)
        text = " | ".join(lines)
        self.assertIn("Интернет: сегодня", text)
        self.assertIn("Кредит: платёж завтра", text)
        self.assertIn("Верните долг: Али", text)
        self.assertNotIn("Зарплата", text)
        self.assertNotIn("Далеко", text)

    def _payment(self):
        today = timezone.localdate()
        RecurringPayment.objects.create(title="Аренда", amount=D(100), type="expense", category=self.exp,
                                        account=self.uzs, next_date=today, anchor_day=today.day)

    def test_notify_once_per_day(self):
        self._payment()
        AppSettings.objects.filter(pk=1).update(notify_enabled=True)
        with mock.patch.object(notify, "show_windows_notification", return_value=True) as show:
            self.assertEqual(notify.notify_due(), 1)
            self.assertEqual(notify.notify_due(), 0)  # сегодня уже показывали
            self.assertEqual(show.call_count, 1)
        self.assertEqual(AppSettings.get().last_notify_date, timezone.localdate())

    def test_disabled_does_nothing(self):
        self._payment()
        with mock.patch.object(notify, "show_windows_notification") as show:
            self.assertEqual(notify.notify_due(), 0)
            show.assert_not_called()

    def test_failed_toast_is_retried(self):
        self._payment()
        AppSettings.objects.filter(pk=1).update(notify_enabled=True)
        with mock.patch.object(notify, "show_windows_notification", return_value=False):
            notify.notify_due()
        self.assertIsNone(AppSettings.get().last_notify_date)

    def test_bell_shows_payments_and_test_view(self):
        self._payment()
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, "Аренда: сегодня")
        with mock.patch.object(notify, "show_windows_notification", return_value=True):
            r = self.client.post(reverse("core:notify_test"))
        self.assertEqual(r.status_code, 302)


class ExtraBackupTests(TransactionTestCase):
    """Копия вне папки проекта."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        self.extra = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.extra, ignore_errors=True)
        self.user = get_user_model().objects.create_user("owner", password="Sekret-Pass-42")

    @override_settings(BACKUP_DIR=TMP)
    def test_copy_goes_to_extra_dir_and_prunes(self):
        AppSettings.objects.filter(pk=1).update(backup_extra_dir=str(self.extra), backup_keep=2)
        for _ in range(3):
            backup.create_backup("auto")
        autos = sorted(self.extra.glob("pf_*_auto*.sqlite3"))
        self.assertEqual(len(autos), 2)  # лишние автокопии удаляются и там
        s = AppSettings.get()
        self.assertIsNotNone(s.last_extra_backup_at)
        self.assertEqual(s.extra_backup_error, "")

    @override_settings(BACKUP_DIR=TMP)
    def test_receipts_are_mirrored(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        (media / "receipts" / "2026" / "05").mkdir(parents=True)
        (media / "receipts" / "2026" / "05" / "a.jpg").write_bytes(b"x")
        AppSettings.objects.filter(pk=1).update(backup_extra_dir=str(self.extra))
        with override_settings(MEDIA_ROOT=str(media)):
            backup.create_backup("manual")
        self.assertTrue((self.extra / "receipts" / "2026" / "05" / "a.jpg").exists())

    @override_settings(BACKUP_DIR=TMP)
    def test_error_is_recorded_not_raised(self):
        blocker = self.extra / "file.txt"
        blocker.write_text("x")
        AppSettings.objects.filter(pk=1).update(backup_extra_dir=str(blocker / "sub"))  # внутри файла нельзя
        backup.create_backup("manual")  # не падает
        self.assertNotEqual(AppSettings.get().extra_backup_error, "")

    @override_settings(BACKUP_DIR=TMP)
    def test_no_extra_dir_means_no_copy(self):
        backup.create_backup("auto")
        self.assertEqual(list(self.extra.iterdir()), [])

    @override_settings(BACKUP_DIR=TMP)
    def test_form_validation(self):
        base = {"auto_backup": "on", "backup_interval_days": 1, "backup_keep": 5}
        ok = BackupSettingsForm({**base, "backup_extra_dir": str(self.extra / "new")}, instance=AppSettings.get())
        self.assertTrue(ok.is_valid(), ok.errors)
        self.assertTrue((self.extra / "new").is_dir())  # папка создана
        self.assertFalse(BackupSettingsForm({**base, "backup_extra_dir": "relative/path"}).is_valid())
        self.assertFalse(BackupSettingsForm({**base, "backup_extra_dir": TMP}).is_valid())  # папка проекта
        self.assertTrue(BackupSettingsForm({**base, "backup_extra_dir": ""}).is_valid())

    @override_settings(BACKUP_DIR=TMP)
    def test_sessions_survive_restore(self):
        from django.contrib.sessions.models import Session
        self.client.force_login(self.user)
        key = self.client.session.session_key
        p = backup.create_backup("manual")
        Session.objects.all().delete()
        self.client.force_login(self.user)
        key = self.client.session.session_key
        backup.restore_from_path(p)
        self.assertTrue(Session.objects.filter(session_key=key).exists())
        self.assertEqual(self.client.get(reverse("core:settings")).status_code, 200)  # всё ещё вошли


class WipeAndImportTests(Fixtures, TransactionTestCase):
    @override_settings(BACKUP_DIR=TMP)
    def test_wipe_keeps_settings_and_rates(self):
        AppSettings.objects.filter(pk=1).update(salary_day=7, simple_mode=False)
        self.tx("expense", 5, date(2026, 5, 1))
        backup.wipe_all_data()
        s = AppSettings.get()
        self.assertEqual((s.salary_day, s.simple_mode), (7, False))
        self.assertEqual(Transaction.objects.count(), 0)
        from apps.core.models import ExchangeRate
        self.assertFalse(ExchangeRate.objects.get(code="USD").is_placeholder)  # курс не сброшен

    def test_import_rejects_unknown_model_and_empty(self):
        self.tx("expense", 5, date(2026, 5, 1))
        for bad in ('[{"model": "auth.user", "pk": 1, "fields": {}}]', "[]", "{}"):
            with self.assertRaises(ValueError):
                backup.import_json(bad)
        self.assertEqual(Transaction.objects.count(), 1)  # данные целы

    @override_settings(BACKUP_DIR=TMP)
    def test_import_old_export_with_removed_field(self):
        self.tx("expense", 5, date(2026, 5, 1))
        data = json.loads(backup.export_json())
        data.append({"model": "budgets.budget", "pk": 99, "fields": {"month": "2026-05-01", "total_limit": "100",
                                                                     "carry_over": True}})
        n = backup.import_json(json.dumps(data))
        self.assertGreater(n, 0)
        from apps.budgets.models import Budget
        self.assertEqual(Budget.objects.get(pk=99).total_limit, 100)

    @override_settings(BACKUP_DIR=TMP)
    def test_export_import_roundtrip_new_models(self):
        loan = Loan.objects.create(name="К", total_amount=D(300), monthly_payment=D(100),
                                   first_payment_date=date(2026, 1, 1))
        LoanPayment.objects.create(loan=loan, amount=D(100), date=date(2026, 1, 1))
        d = Debt.objects.create(person="Али", direction="owe_me", amount=D(50), date=date(2026, 1, 1))
        DebtPayment.objects.create(debt=d, amount=D(20), date=date(2026, 1, 2))
        text = backup.export_json()
        backup.wipe_all_data()
        self.assertEqual(Loan.objects.count() + Debt.objects.count(), 0)
        backup.import_json(text)
        self.assertEqual(Loan.objects.get().paid, 100)
        self.assertEqual(Debt.objects.get().remaining, 30)


class QuickEntryTests(Base):
    def test_suggestions_and_chips_from_history(self):
        for _ in range(3):
            self.tx("expense", 15000, date(2026, 5, 1), title="Такси")
        self.tx("expense", 80000, date(2026, 5, 2), title="Обед")
        form = TransactionForm()
        sug = json.loads(form.fields["title"].widget.attrs["data-suggest"])
        self.assertEqual(sug["Такси"]["t"], "expense")
        self.assertEqual(sug["Такси"]["a"], "15000")
        self.assertEqual(sug["Такси"]["c"], self.exp.pk)
        self.assertEqual([c["title"] for c in form.quick_chips], ["Такси"])  # только повторяющиеся
        self.assertIn("15 000", form.quick_chips[0]["amount_text"])
        self.assertIn('id="titleSuggest"', str(form["title"]))

    def test_last_category_per_type(self):
        self.tx("expense", 1, date(2026, 5, 1), cat=self.exp)
        self.tx("expense", 1, date(2026, 5, 2), cat=self.exp2)
        form = TransactionForm()
        last = json.loads(form.fields["category"].widget.attrs["data-last"])
        self.assertEqual(last["expense"], self.exp2.pk)

    def test_no_suggestions_when_editing(self):
        tx = self.tx("expense", 1, date(2026, 5, 1))
        form = TransactionForm(instance=tx)
        self.assertNotIn("data-suggest", form.fields["title"].widget.attrs)
        self.assertEqual(form.quick_chips, [])

    def test_chips_rendered_in_modal(self):
        for _ in range(2):
            self.tx("expense", 5000, date(2026, 5, 1), title="Кофе")
        r = self.client.get(reverse("transactions:add"), **AJAX)
        self.assertContains(r, "data-quick")
        self.assertContains(r, "Кофе")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReceiptTests(Base):
    def tearDown(self):
        from django.conf import settings
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        Path(settings.MEDIA_ROOT).mkdir(parents=True, exist_ok=True)

    def form(self):
        data = {"type": "expense", "title": "Холодильник", "amount": "5 000 000", "date": "2026-05-01",
                "category": self.exp.pk, "account": self.uzs.pk}
        return data

    def post_with_file(self, name="chek.jpg", content=b"\xff\xd8\xff data", **kw):
        f = SimpleUploadedFile(name, content, content_type="image/jpeg")
        return self.client.post(reverse("transactions:add"), {**self.form(), "receipt": f, **kw}, **AJAX)

    def test_upload_and_download(self):
        r = self.post_with_file()
        self.assertEqual(r.json(), {"ok": True})
        tx = Transaction.objects.get()
        self.assertTrue(tx.receipt.name.startswith("receipts/"))
        r = self.client.get(reverse("transactions:receipt", args=[tx.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), b"\xff\xd8\xff data")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["Content-Type"], "image/jpeg")

    def test_receipt_requires_login(self):
        self.post_with_file()
        tx = Transaction.objects.get()
        self.client.logout()
        r = self.client.get(reverse("transactions:receipt", args=[tx.pk]))
        self.assertEqual(r.status_code, 302)

    def test_bad_extension_and_size_rejected(self):
        r = self.post_with_file(name="virus.exe")
        self.assertEqual(r.status_code, 422)
        r = self.post_with_file(name="big.jpg", content=b"x" * (8 * 1024 * 1024 + 1))
        self.assertEqual(r.status_code, 422)
        self.assertFalse(Transaction.objects.exists())

    def test_no_receipt_404(self):
        tx = self.tx("expense", 5, date(2026, 5, 1))
        self.assertEqual(self.client.get(reverse("transactions:receipt", args=[tx.pk])).status_code, 404)

    def test_delete_transaction_removes_file(self):
        self.post_with_file()
        tx = Transaction.objects.get()
        path = Path(tx.receipt.path)
        self.assertTrue(path.exists())
        self.client.post(reverse("transactions:delete", args=[tx.pk]), **AJAX)
        self.assertFalse(path.exists())

    def test_replace_and_clear(self):
        self.post_with_file()
        tx = Transaction.objects.get()
        old = Path(tx.receipt.path)
        f = SimpleUploadedFile("new.png", b"\x89PNG data", content_type="image/png")
        r = self.client.post(reverse("transactions:edit", args=[tx.pk]), {**self.form(), "receipt": f}, **AJAX)
        self.assertEqual(r.json(), {"ok": True})
        tx.refresh_from_db()
        self.assertFalse(old.exists())  # заменённый файл убран с диска
        self.assertTrue(Path(tx.receipt.path).exists())
        # без нового файла чек сохраняется
        self.client.post(reverse("transactions:edit", args=[tx.pk]), self.form(), **AJAX)
        tx.refresh_from_db()
        self.assertTrue(tx.receipt)
        # удаление чека
        kept = Path(tx.receipt.path)
        self.client.post(reverse("transactions:edit", args=[tx.pk]), {**self.form(), "receipt_clear": "on"}, **AJAX)
        tx.refresh_from_db()
        self.assertFalse(tx.receipt)
        self.assertFalse(kept.exists())

    def test_wipe_does_not_delete_files(self):
        self.post_with_file()
        path = Path(Transaction.objects.get().receipt.path)
        backup.wipe_all_data()
        self.assertTrue(path.exists())  # файлы не стираем при полной замене данных

    def test_edit_form_shows_current_receipt_link(self):
        self.post_with_file()
        tx = Transaction.objects.get()
        r = self.client.get(reverse("transactions:edit", args=[tx.pk]), **AJAX)
        self.assertContains(r, reverse("transactions:receipt", args=[tx.pk]))
        self.assertContains(r, "receipt_clear")


class SimpleModeTests(Base):
    def test_form_hides_payment_method_in_simple_mode(self):
        self.assertNotIn("payment_method", TransactionForm().fields)
        full_mode()
        self.assertIn("payment_method", TransactionForm().fields)

    def test_nav_simple_and_full(self):
        r = self.client.get(reverse("core:dashboard"))
        titles = [n["title"] for n in r.context["nav"]]
        self.assertEqual(titles, ["Дашборд", "Операции", "Счета", "Бюджет", "Цели", "Платежи", "Настройки"])
        Account.objects.filter(pk=self.usd.pk).update(is_active=False)  # остался один счёт
        titles = [n["title"] for n in self.client.get(reverse("core:dashboard")).context["nav"]]
        self.assertNotIn("Счета", titles)
        full_mode()
        titles = [n["title"] for n in self.client.get(reverse("core:dashboard")).context["nav"]]
        for t in ("Аналитика", "Категории", "Отчёты", "Счета"):
            self.assertIn(t, titles)

    def test_payments_nav_active_on_loans_and_debts(self):
        for name in ("loans:list", "debts:list", "recurring:list"):
            nav = self.client.get(reverse(name)).context["nav"]
            self.assertEqual([n["title"] for n in nav if n["active"]], ["Платежи"], name)

    def test_account_and_goal_forms_without_currency(self):
        from apps.accounts.forms import AccountForm
        from apps.goals.forms import GoalForm
        Account.objects.all().delete()
        AppSettings.objects.filter(pk=1).update(base_currency="UZS")
        f = AccountForm({"name": "Касса", "type": "cash", "initial_balance": "0", "color": "#111111"})
        self.assertNotIn("currency", f.fields)
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.save().currency, "UZS")
        g = GoalForm({"name": "Цель", "target_amount": "1 000 000", "icon": "target", "color": "#111111"})
        self.assertNotIn("currency", g.fields)
        self.assertTrue(g.is_valid(), g.errors)
        self.assertEqual(g.save().currency, "UZS")
        full_mode()
        self.assertIn("currency", AccountForm().fields)

    def test_currency_tab_hidden_in_simple_mode(self):
        r = self.client.get(reverse("core:settings"))
        self.assertNotContains(r, 'data-bs-target="#tab-currency"')
        self.assertContains(r, 'data-bs-target="#tab-salary"')
        full_mode()
        self.assertContains(self.client.get(reverse("core:settings")), 'data-bs-target="#tab-currency"')

    def test_tips_hidden_by_default(self):
        self.tx("expense", 10, date.today())
        self.assertEqual(self.client.get(reverse("core:dashboard")).context["tips"], [])
        AppSettings.objects.filter(pk=1).update(show_tips=True)
        self.assertTrue(self.client.get(reverse("core:dashboard")).context["tips"])

    def test_general_form_keeps_currency_in_simple_mode(self):
        AppSettings.objects.filter(pk=1).update(base_currency="USD")
        self.client.post(reverse("core:settings"), {"form": "general", "date_format": "d.m.Y", "time_format": "H:i",
                                                    "week_start": 0, "theme": "auto", "warn_threshold": 80,
                                                    "simple_mode": "on"})
        self.assertEqual(AppSettings.get().base_currency, "USD")

    def test_transactions_list_hides_account_and_payment_columns(self):
        self.tx("expense", 10, date.today())
        Account.objects.filter(pk=self.usd.pk).update(is_active=False)
        r = self.client.get(reverse("transactions:list"))
        self.assertNotContains(r, "Оплата</th>")
        self.assertNotContains(r, 'name="account"')


class CategorySeedTests(TestCase):
    def test_defaults_for_salary_earner(self):
        names = lambda k: set(Category.objects.filter(type=k, is_active=True).values_list("name", flat=True))  # noqa
        self.assertTrue({"Зарплата", "Аванс", "Премия", "Возврат долга"} <= names("income"))
        self.assertFalse({"Бизнес", "Фриланс", "Инвестиции"} & names("income"))
        self.assertTrue({"Кафе и доставка", "Подписки", "Красота и уход", "Праздники и подарки", "Помощь родным",
                         "Благотворительность", "Кредиты и рассрочки"} <= names("expense"))
        self.assertNotIn("Кредиты", names("expense"))
        self.assertEqual(Category.objects.filter(type="saving", is_return=True).count(), 1)
        # скрытые категории остаются в базе
        self.assertTrue(Category.objects.filter(name="Бизнес", type="income", is_active=False).exists())


class PagesAndMoneyTests(Base):
    def test_new_pages_require_login(self):
        self.client.logout()
        for name in ("loans:list", "debts:list", "core:notify_test"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_manifest_and_icons_public(self):
        self.client.logout()
        r = self.client.get(reverse("core:manifest"))
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["display"], "standalone")
        self.assertTrue(all(i["src"].startswith("/static/icons/") for i in data["icons"]))
        self.assertTrue(Path(__file__).resolve().parents[2].joinpath("static/icons/icon-192.png").exists())

    def test_removed_features_are_gone(self):
        from django.urls import NoReverseMatch
        for name, args in (("reports:year", []), ("reports:categories", []), ("reports:summary", []),
                           ("core:demo_load", []), ("budgets:copy", ["2026-05"])):
            with self.assertRaises(NoReverseMatch):
                reverse(name, args=args)
        r = self.client.get(reverse("core:settings") + "?tab=data")
        self.assertNotContains(r, "Демонстрационные данные")

    def test_filter_accepts_spaced_amounts(self):
        self.tx("expense", 500, date(2026, 5, 1), title="Мало")
        self.tx("expense", 1_500_000, date(2026, 5, 2), title="Много")
        r = self.client.get(reverse("transactions:list") + "?min_amount=1+000+000")
        self.assertEqual([t.title for t in r.context["page"]], ["Много"])

    def test_amount_inputs_are_grouped_everywhere(self):
        from apps.budgets.forms import CategoryLimitForm
        from apps.budgets.models import Budget
        from apps.goals.forms import ContributionForm, GoalForm
        from apps.recurring.forms import RecurringForm
        b = Budget.objects.create(month=date(2026, 5, 1), total_limit=0)
        g = Goal.objects.create(name="Г", target_amount=1)
        for form in (TransactionForm(), RecurringForm(), GoalForm(), ContributionForm(goal=g),
                     CategoryLimitForm(budget=b)):
            money = [n for n, f in form.fields.items() if isinstance(f.widget, MoneyInput)]
            self.assertTrue(money, form.__class__.__name__)
        self.assertIn('data-money', str(TransactionForm()["amount"]))

    def test_settings_page_all_tabs_render(self):
        for tab in ("general", "salary", "currency", "backup", "data", "security"):
            self.assertEqual(self.client.get(reverse("core:settings") + f"?tab={tab}").status_code, 200)
        full_mode()
        self.assertContains(self.client.get(reverse("core:settings") + "?tab=currency"), "rate_USD")

    def test_budget_page_without_carry_over(self):
        from apps.budgets.models import Budget
        Budget.objects.create(month=timezone.localdate().replace(day=1), total_limit=1000)
        r = self.client.get(reverse("budgets:index"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Перенос остатка")
