import json
import shutil
import tempfile
from datetime import date
from decimal import Decimal as D

from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from apps.accounts.forms import TransferForm
from apps.accounts.models import Account, Transfer
from apps.budgets.models import Budget
from apps.budgets.services import month_status
from apps.categories.models import Category
from apps.core import backup
from apps.core.dateutils import add_months, period_range
from apps.core.models import AppSettings, ExchangeRate
from apps.core.services import (Converter, account_balances, balance_history, expense_by_category, period_totals,
                                total_balance)
from apps.goals.models import Goal, GoalContribution
from apps.recurring.models import RecurringPayment, process_due
from apps.reports.exports import pdf_month, to_csv, to_xlsx
from apps.reports.imports import import_csv
from apps.transactions.filters import filter_transactions
from apps.transactions.forms import TransactionForm
from apps.transactions.models import Transaction

TMP = tempfile.mkdtemp()


class Fixtures:
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.user = get_user_model().objects.create_user("owner", password="Sekret-Pass-42")
        self.client.force_login(self.user)
        ExchangeRate.objects.filter(code="USD").update(rate_uzs=D("10000"), is_placeholder=False)
        self.exp = Category.objects.get(name="Продукты")
        self.exp2 = Category.objects.get(name="Транспорт")
        self.inc = Category.objects.get(name="Зарплата")
        self.uzs = Account.objects.create(name="Карта", currency="UZS", initial_balance=1000)
        self.usd = Account.objects.create(name="USD", currency="USD", initial_balance=10)

    def tx(self, kind, amount, d, acc=None, cat=None, title="t"):
        cat = cat or (self.inc if kind == "income" else self.exp)
        return Transaction.objects.create(title=title, amount=D(str(amount)), type=kind, category=cat, date=d,
                                          account=acc or self.uzs)


class Base(Fixtures, TestCase):
    pass


class FinanceTests(Base):
    def test_balance_income_expense(self):
        self.tx("income", 5000, date(2026, 5, 1))
        self.tx("expense", 1200, date(2026, 5, 2))
        bal = {r["account"].name: r["balance"] for r in account_balances(Converter("UZS"))}
        self.assertEqual(bal["Карта"], D(1000 + 5000 - 1200))

    def test_transfer_not_income_or_expense_and_no_double_count(self):
        self.tx("income", 5000, date(2026, 5, 1))
        conv = Converter("UZS")
        before = total_balance(conv)
        Transfer.objects.create(from_account=self.uzs, to_account=self.usd, amount=D(100000), to_amount=D(10),
                                date=date(2026, 5, 3))
        # итог по сумме не изменился (10 USD = 100000 UZS по курсу 10000)... но остаток UZS уменьшился
        t = period_totals(conv, date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual(t["income"], 5000)
        self.assertEqual(t["expense"], 0)  # перевод не расход
        bal = {r["account"].name: r["balance"] for r in account_balances(conv)}
        self.assertEqual(bal["Карта"], D(1000 + 5000 - 100000))
        self.assertEqual(bal["USD"], D(20))
        self.assertEqual(total_balance(conv), before - 100000 + 10 * 10000)

    def test_transfer_same_account_rejected(self):
        f = TransferForm({"from_account": self.uzs.pk, "to_account": self.uzs.pk, "amount": "10", "date": "2026-05-01"})
        self.assertFalse(f.is_valid())

    def test_transfer_cross_currency_auto_amount(self):
        f = TransferForm({"from_account": self.uzs.pk, "to_account": self.usd.pk, "amount": "50000",
                          "date": "2026-05-01"})
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.save().to_amount, D("5.00"))

    def test_multicurrency_conversion(self):
        self.tx("expense", 2, date(2026, 5, 1), acc=self.usd)       # 2 USD = 20000 UZS
        self.tx("expense", 30000, date(2026, 5, 1))
        t = period_totals(Converter("UZS"), date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual(t["expense"], D(50000))
        t2 = period_totals(Converter("USD"), date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual(t2["expense"], D(5))

    def test_savings_rate(self):
        self.tx("income", 1000, date(2026, 5, 1))
        self.tx("expense", 250, date(2026, 5, 2))
        t = period_totals(Converter("UZS"), date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual(t["net"], 750)
        self.assertEqual(t["savings_rate"], D(75))
        self.assertEqual(t["expense_ratio"], D(25))

    def test_category_breakdown_shares(self):
        self.tx("expense", 300, date(2026, 5, 1), cat=self.exp)
        self.tx("expense", 100, date(2026, 5, 2), cat=self.exp2)
        rows = expense_by_category(Converter("UZS"), date(2026, 5, 1), date(2026, 5, 31))
        self.assertEqual([r["name"] for r in rows], ["Продукты", "Транспорт"])
        self.assertEqual(rows[0]["share"], D(75))

    def test_balance_history_matches_current(self):
        today = date(2026, 5, 20)
        self.tx("income", 5000, date(2026, 4, 10))
        self.tx("expense", 700, date(2026, 5, 2))
        conv = Converter("UZS")
        hist = balance_history(conv, today, 3)
        self.assertEqual(hist[-1]["balance"], total_balance(conv))
        self.assertEqual(hist[-2]["balance"], total_balance(conv) + 700)   # конец апреля
        self.assertEqual(hist[-3]["balance"], total_balance(conv) + 700 - 5000)  # конец марта

    def test_transaction_form_validation(self):
        base = {"title": "x", "amount": "10", "date": "2026-05-01", "category": self.exp.pk,
                "account": self.uzs.pk, "payment_method": "card"}
        self.assertTrue(TransactionForm({**base, "type": "expense"}).is_valid())
        self.assertFalse(TransactionForm({**base, "type": "income"}).is_valid())  # категория расхода
        self.assertFalse(TransactionForm({**base, "type": "expense", "amount": "0"}).is_valid())
        self.assertFalse(TransactionForm({**base, "type": "expense", "amount": "-5"}).is_valid())
        self.assertFalse(TransactionForm({**base, "type": "expense", "title": "  "}).is_valid())

    def test_transaction_form_repeat_creates_recurring(self):
        f = TransactionForm({"type": "expense", "title": "Аренда", "amount": "100", "date": "2026-01-31",
                             "category": self.exp.pk, "account": self.uzs.pk, "payment_method": "card",
                             "repeat": "on", "frequency": "monthly"})
        self.assertTrue(f.is_valid(), f.errors)
        tx = f.save()
        rp = RecurringPayment.objects.get()
        self.assertEqual(rp.next_date, date(2026, 2, 28))
        self.assertTrue(tx.is_recurring)


class BudgetTests(Base):
    def test_status_and_states(self):
        m = date(2026, 5, 1)
        b = Budget.objects.create(month=m, total_limit=1000)
        b.limits.create(category=self.exp, limit=D(200))
        self.tx("expense", 150, date(2026, 5, 3))
        st = month_status(m, Converter("UZS"))
        self.assertEqual(st["rows"][0]["state"], "ok")  # 75% < порога 80%
        self.tx("expense", 15, date(2026, 5, 3))
        self.assertEqual(month_status(m, Converter("UZS"))["rows"][0]["state"], "warn")  # 82.5%
        Transaction.objects.filter(amount=15).delete()
        self.tx("expense", 100, date(2026, 5, 4))
        st = month_status(m, Converter("UZS"))
        self.assertEqual(st["rows"][0]["state"], "over")
        self.assertEqual(st["spent"], 250)
        self.assertEqual(st["state"], "ok")


class GoalTests(Base):
    def test_progress(self):
        g = Goal.objects.create(name="Авто", target_amount=1000, currency="UZS")
        GoalContribution.objects.create(goal=g, amount=300, date=date(2026, 1, 1))
        GoalContribution.objects.create(goal=g, amount=-100, date=date(2026, 1, 2))
        g = Goal.objects.get(pk=g.pk)
        self.assertEqual(g.current, 200)
        self.assertEqual(g.percent, 20)
        self.assertEqual(g.remaining, 800)
        self.assertFalse(g.is_done)

    def test_cannot_withdraw_more_than_saved(self):
        from apps.goals.forms import ContributionForm
        g = Goal.objects.create(name="Г", target_amount=1000)
        GoalContribution.objects.create(goal=g, amount=100, date=date(2026, 1, 1))
        f = ContributionForm({"kind": "withdraw", "amount": "150", "date": "2026-01-02"}, goal=g)
        self.assertFalse(f.is_valid())


class RecurringTests(Base):
    def mk(self, **kw):
        d = dict(title="Аренда", amount=D(100), type="expense", category=self.exp, account=self.uzs,
                 frequency="monthly", next_date=date(2026, 1, 31), anchor_day=31, auto_post=True)
        d.update(kw)
        return RecurringPayment.objects.create(**d)

    def test_month_end_anchor(self):
        rp = self.mk()
        self.assertEqual(rp.following(date(2026, 1, 31)), date(2026, 2, 28))
        self.assertEqual(rp.following(date(2026, 2, 28)), date(2026, 3, 31))

    def test_catch_up_and_idempotent(self):
        rp = self.mk(next_date=date(2026, 1, 15), anchor_day=15)
        n = process_due(date(2026, 4, 20))
        self.assertEqual(n, 4)  # 15 янв, фев, мар, апр
        rp.refresh_from_db()
        self.assertEqual(rp.next_date, date(2026, 5, 15))
        self.assertEqual(Transaction.objects.filter(recurring_source=rp).count(), 4)
        self.assertEqual(process_due(date(2026, 4, 20)), 0)

    def test_reminder_not_auto_posted_and_end_date(self):
        self.mk(auto_post=False)
        self.assertEqual(process_due(date(2026, 6, 1)), 0)
        rp = self.mk(title="Подписка", end_date=date(2026, 2, 28), next_date=date(2026, 1, 15), anchor_day=15)
        process_due(date(2026, 6, 1))
        rp.refresh_from_db()
        self.assertEqual(Transaction.objects.filter(recurring_source=rp).count(), 2)
        self.assertFalse(rp.is_active)

    def test_weekly(self):
        rp = self.mk(frequency="weekly", next_date=date(2026, 1, 1))
        self.assertEqual(rp.following(date(2026, 1, 1)), date(2026, 1, 8))


class DatesTests(TestCase):
    def test_ranges(self):
        d = date(2026, 5, 20)  # среда
        self.assertEqual(period_range("week", d, 0), (date(2026, 5, 18), date(2026, 5, 24)))
        self.assertEqual(period_range("week", d, 6), (date(2026, 5, 17), date(2026, 5, 23)))
        self.assertEqual(period_range("month", d), (date(2026, 5, 1), date(2026, 5, 31)))
        self.assertEqual(period_range("quarter", d), (date(2026, 4, 1), date(2026, 6, 30)))
        self.assertEqual(period_range("year", d), (date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))


class FilterTests(Base):
    def test_filters_and_cyrillic_search(self):
        self.tx("expense", 100, date(2026, 5, 1), title="Кофе Утренний")
        self.tx("expense", 900, date(2026, 5, 2), title="Бензин")
        self.tx("income", 5000, date(2026, 6, 1), title="Зарплата")
        from django.http import QueryDict as Q
        self.assertEqual(filter_transactions(Q("q=КОФЕ")).count(), 1)
        self.assertEqual(filter_transactions(Q("type=income")).count(), 1)
        self.assertEqual(filter_transactions(Q("min_amount=500&max_amount=1000")).count(), 1)
        self.assertEqual(filter_transactions(Q("date_from=2026-05-02&date_to=2026-05-31")).count(), 1)
        self.assertEqual(filter_transactions(Q(f"category={self.inc.pk}")).count(), 1)
        self.assertEqual(filter_transactions(Q("sort=amount")).first().title, "Зарплата")
        self.assertEqual(filter_transactions(Q("sort=-amount")).first().title, "Кофе Утренний")


class _TxBase(Fixtures, TransactionTestCase):
    """Бэкап/восстановление пишут в соединение напрямую — нужен режим без обёртки-транзакции."""


@override_settings(BACKUP_DIR=TMP)
class BackupExportTests(_TxBase):
    def test_backup_restore_roundtrip(self):
        self.tx("income", 777, date(2026, 5, 1), title="До копии")
        p = backup.create_backup("manual")
        self.tx("income", 1, date(2026, 5, 2), title="После копии")
        self.assertEqual(Transaction.objects.count(), 2)
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.user.set_password("New-Pass-After-Backup-7")
        self.user.save()
        backup.restore_from_path(p)
        self.assertEqual(list(Transaction.objects.values_list("title", flat=True)), ["До копии"])
        # учётная запись не откатывается вместе с данными
        self.assertTrue(User.objects.get(username="owner").check_password("New-Pass-After-Backup-7"))
        self.assertTrue(any(b["kind"].startswith("prerestore") for b in backup.list_backups()))

    def test_restore_rejects_garbage(self):
        from pathlib import Path
        bad = Path(TMP) / "x.sqlite3"
        bad.write_text("not a db")
        with self.assertRaises(ValueError):
            backup.validate_backup_file(bad)

    def test_backup_path_traversal(self):
        with self.assertRaises(ValueError):
            backup.backup_path("../../etc/passwd")

    def test_json_export_import_roundtrip(self):
        self.tx("expense", 42, date(2026, 5, 1), title="Туда-обратно")
        Budget.objects.create(month=date(2026, 5, 1), total_limit=10)
        data = backup.export_json()
        Transaction.objects.all().delete()
        Account.objects.all().delete()
        backup.import_json(data)
        self.assertEqual(Transaction.objects.get().title, "Туда-обратно")
        self.assertEqual(Account.objects.count(), 2)
        self.assertEqual(Budget.objects.count(), 1)

    def test_bad_json_import_leaves_data_untouched(self):
        self.tx("expense", 42, date(2026, 5, 1))
        with self.assertRaises(Exception):
            backup.import_json("[{\"model\": \"nope.nope\", \"pk\": 1, \"fields\": {}}]")
        self.assertEqual(Transaction.objects.count(), 1)

    def test_csv_export_import(self):
        self.tx("expense", 42.5, date(2026, 5, 1), title="Кофе")
        self.tx("income", 100, date(2026, 5, 2), title="Подарок")
        data = to_csv(Transaction.objects.select_related("category", "account"))
        Transaction.objects.all().delete()
        n, errors = import_csv(data)
        self.assertEqual((n, errors), (2, []))
        self.assertEqual(Transaction.objects.get(title="Кофе").amount, D("42.50"))

    def test_csv_import_errors_all_or_nothing(self):
        csv_bad = "Дата;Название;Тип;Категория;Сумма;Счёт\n2026-05-01;ok;Расход;Продукты;10;Карта\n2026-05-01;bad;Расход;Нет такой;10;Карта\n"
        n, errors = import_csv(csv_bad.encode())
        self.assertEqual(n, 0)
        self.assertTrue(errors)
        self.assertEqual(Transaction.objects.count(), 0)

    def test_xlsx_and_pdfs_generate(self):
        self.tx("income", 5000, date(2026, 5, 1))
        self.tx("expense", 700, date(2026, 5, 2))
        self.assertTrue(to_xlsx(Transaction.objects.select_related("category", "account")).startswith(b"PK"))
        self.assertTrue(pdf_month(2026, 5).startswith(b"%PDF"))


@override_settings(BACKUP_DIR=TMP)
class ViewSmokeTests(Base):
    def test_all_pages_ok(self):
        self.tx("expense", 10, date.today())
        g = Goal.objects.create(name="Г", target_amount=100)
        for name in ("core:dashboard", "transactions:list", "categories:list", "accounts:list", "budgets:index",
                     "goals:list", "analytics:index", "recurring:list", "reports:index", "core:settings",
                     "loans:list", "debts:list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("goals:detail", args=[g.pk])).status_code, 200)
        for period in ("week", "month", "quarter", "year", "custom"):
            self.assertEqual(self.client.get(reverse("analytics:index") + f"?period={period}").status_code, 200)

    def test_crud_via_views(self):
        r = self.client.post(reverse("transactions:add"), {
            "type": "expense", "title": "Тест", "amount": "55.5", "date": "2026-05-01", "category": self.exp.pk,
            "account": self.uzs.pk, "payment_method": "cash"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.json(), {"ok": True})
        tx = Transaction.objects.get(title="Тест")
        r = self.client.post(reverse("transactions:edit", args=[tx.pk]), {
            "type": "expense", "title": "Тест2", "amount": "60", "date": "2026-05-01", "category": self.exp.pk,
            "account": self.uzs.pk, "payment_method": "cash"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 200)
        tx.refresh_from_db()
        self.assertEqual((tx.title, tx.amount), ("Тест2", D("60")))
        r = self.client.post(reverse("transactions:delete", args=[tx.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertTrue(r.json()["ok"])
        self.assertFalse(Transaction.objects.exists())

    def test_invalid_post_returns_422(self):
        r = self.client.post(reverse("transactions:add"), {"title": ""}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 422)

    def test_protected_deletes(self):
        self.tx("expense", 1, date(2026, 5, 1))
        r = self.client.post(reverse("accounts:delete", args=[self.uzs.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 409)
        r = self.client.post(reverse("categories:delete", args=[self.exp.pk]), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 409)

    def test_settings_currency_change_and_rates(self):
        AppSettings.objects.filter(pk=1).update(simple_mode=False)  # в простом режиме валюту не спрашиваем
        r = self.client.post(reverse("core:settings"), {"form": "general", "base_currency": "USD", "date_format": "Y-m-d",
                             "time_format": "H:i", "week_start": 0, "theme": "dark", "warn_threshold": 90})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(AppSettings.get().base_currency, "USD")
        self.client.post(reverse("core:rates_save"), {"rate_USD": "12 800,5", "rate_EUR": "abc"})
        self.assertEqual(ExchangeRate.objects.get(code="EUR").is_placeholder, True)

    def test_demo_loads_and_wipe(self):
        from apps.core import demo
        n = demo.reset_and_load()
        self.assertGreater(n, 100)
        # переводы в демо не попадают в доходы/расходы
        self.assertFalse(Transaction.objects.filter(title__icontains="перевод").exists())
        backup.wipe_all_data()
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertTrue(Category.objects.exists())


class AuthTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def User(self):
        from django.contrib.auth import get_user_model
        return get_user_model()

    def test_anonymous_redirected_to_login_and_setup(self):
        r = self.client.get(reverse("core:dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.url.startswith(reverse("users:login")))
        # пользователей ещё нет — со страницы входа ведёт на создание учётной записи
        self.assertRedirects(self.client.get(reverse("users:login")), reverse("users:setup"))

    def test_ajax_gets_401(self):
        r = self.client.get(reverse("transactions:add"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r["X-Login-Url"], reverse("users:login"))

    def test_setup_stores_only_hash_and_closes(self):
        r = self.client.post(reverse("users:setup"), {"username": "boss", "password1": "Very-Strong-123",
                                                      "password2": "Very-Strong-123"})
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        u = self.User().objects.get(username="boss")
        self.assertNotIn("Very-Strong-123", u.password)
        self.assertTrue(u.password.startswith(("pbkdf2_sha256$", "md5$")))
        self.assertTrue(u.check_password("Very-Strong-123"))
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)
        # второй раз создать учётную запись нельзя
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("users:setup")), reverse("users:login"))
        self.client.post(reverse("users:setup"), {"username": "evil", "password1": "Very-Strong-123",
                                                  "password2": "Very-Strong-123"})
        self.assertFalse(self.User().objects.filter(username="evil").exists())

    def test_weak_password_rejected(self):
        r = self.client.post(reverse("users:setup"), {"username": "boss", "password1": "123", "password2": "123"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self.User().objects.exists())

    def test_login_logout_and_safe_next(self):
        self.User().objects.create_user("boss", password="Very-Strong-123")
        r = self.client.post(reverse("users:login"), {"username": "boss", "password": "wrong"})
        self.assertContains(r, "Неверный логин или пароль")
        r = self.client.post(reverse("users:login") + "?next=https://evil.example/",
                             {"username": "boss", "password": "Very-Strong-123", "next": "https://evil.example/"})
        self.assertRedirects(r, reverse("core:dashboard"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("core:settings")).status_code, 200)
        self.assertEqual(self.client.get(reverse("users:logout")).status_code, 405)  # только POST
        self.client.post(reverse("users:logout"))
        self.assertEqual(self.client.get(reverse("core:settings")).status_code, 302)

    def test_bruteforce_lockout(self):
        self.User().objects.create_user("boss", password="Very-Strong-123")
        for _ in range(5):
            self.client.post(reverse("users:login"), {"username": "boss", "password": "bad"})
        r = self.client.post(reverse("users:login"), {"username": "boss", "password": "Very-Strong-123"})
        self.assertContains(r, "Слишком много неудачных попыток")
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 302)

    def test_password_change(self):
        u = self.User().objects.create_user("boss", password="Very-Strong-123")
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("users:password_change")).status_code, 200)
        r = self.client.post(reverse("users:password_change"), {
            "old_password": "Very-Strong-123", "new_password1": "Other-Strong-456", "new_password2": "Other-Strong-456"})
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertTrue(u.check_password("Other-Strong-456"))
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)  # сессия сохранилась


class MoneyInputTests(Base):
    def test_widget_groups_digits(self):
        from apps.core.forms import MoneyInput
        w = MoneyInput()
        self.assertEqual(w.format_value(D("31000000.00")), "31 000 000")
        self.assertEqual(w.format_value("1500.50"), "1 500.5")
        self.assertEqual(w.format_value("12"), "12")
        self.assertEqual(w.format_value("abc"), "abc")
        self.assertIsNone(w.format_value(None))

    def test_form_accepts_spaces_and_comma(self):
        for raw, want in (("31 000 000", D("31000000")), ("31\u00a0000\u00a0000", D("31000000")),
                          ("1 500,5", D("1500.5")), ("250", D("250"))):
            form = TransactionForm({"type": "expense", "title": "t", "amount": raw, "date": "2026-05-01",
                                    "category": self.exp.pk, "account": self.uzs.pk, "payment_method": "cash"})
            self.assertTrue(form.is_valid(), (raw, form.errors))
            self.assertEqual(form.cleaned_data["amount"], want)

    def test_rendered_field_is_formatted_text_input(self):
        tx = self.tx("expense", 31000000, date(2026, 5, 1))
        html = str(TransactionForm(instance=tx)["amount"])
        self.assertIn('value="31 000 000"', html)
        self.assertIn("data-money", html)
        self.assertNotIn('type="number"', html)


class OptionalAccountTests(Base):
    def post_tx(self, **extra):
        data = {"type": "expense", "title": "Хлеб", "amount": "5 000", "date": "2026-05-01",
                "category": self.exp.pk, "payment_method": "cash", **extra}
        return TransactionForm(data)

    def test_no_accounts_field_hidden_and_default_created(self):
        Account.objects.all().delete()
        form = self.post_tx()
        self.assertTrue(form.fields["account"].widget.is_hidden)
        self.assertTrue(form.is_valid(), form.errors)
        tx = form.save()
        self.assertEqual(tx.account.name, "Основной счёт")
        self.assertEqual(Account.objects.count(), 1)
        self.assertEqual(Account.objects.get().currency, AppSettings.get().base_currency)

    def test_single_account_used_automatically(self):
        self.usd.delete()
        form = self.post_tx()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().account, self.uzs)
        self.assertEqual(Account.objects.count(), 1)

    def test_two_accounts_keep_required_select(self):
        form = TransactionForm()
        self.assertFalse(form.fields["account"].widget.is_hidden)
        self.assertFalse(self.post_tx().is_valid())  # счёт не выбран

    def test_add_view_without_accounts(self):
        Account.objects.all().delete()
        r = self.client.get(reverse("transactions:add"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Выберите счёт")
