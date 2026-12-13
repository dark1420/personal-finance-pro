"""Демонстрационные данные для первого запуска (детерминированные, относительно сегодняшней даты)."""
import random
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .dateutils import add_months, month_start


def _cat(name, kind):
    from apps.categories.models import Category
    return Category.objects.get(name=name, type=kind)


@transaction.atomic
def reset_and_load():
    from . import backup
    backup.wipe_all_data()
    return load()


def load(seed: int = 7):
    from apps.accounts.models import Account, Transfer
    from apps.budgets.models import Budget
    from apps.goals.models import Goal, GoalContribution
    from apps.recurring.models import RecurringPayment
    from apps.transactions.models import Transaction
    from .models import AppSettings
    from .services import Converter

    rnd = random.Random(seed)
    today = timezone.localdate()
    AppSettings.objects.filter(pk=1).update(base_currency="UZS")
    conv = Converter("UZS")

    cash = Account.objects.create(name="Наличные", type="cash", currency="UZS", initial_balance=1_500_000, color="#16A36A")
    card = Account.objects.create(name="Карта Uzcard", type="card", currency="UZS", initial_balance=3_000_000, color="#635BFF")
    usd = Account.objects.create(name="Накопительный USD", type="savings", currency="USD", initial_balance=1200, color="#FFB547")

    def tx(d, title, amount, kind, cat, acc=card, pm="card", recurring=None, comment=""):
        if d > today:
            return None
        return Transaction.objects.create(
            title=title, amount=Decimal(str(round(amount, 2))), type=kind, category=_cat(cat, kind), date=d,
            account=acc, payment_method=pm, comment=comment, is_recurring=bool(recurring), recurring_source=recurring)

    # Повторяющиеся платежи (следующая дата — в будущем)
    def make_rp(title, amount, kind, cat, day, acc=card, pm="card"):
        nxt = month_start(today).replace(day=min(day, 28))
        if nxt <= today:
            nxt = add_months(month_start(today), 1).replace(day=min(day, 28))
        return RecurringPayment.objects.create(
            title=title, amount=amount, type=kind, category=_cat(cat, kind), account=acc, payment_method=pm,
            frequency="monthly", next_date=nxt, anchor_day=min(day, 28), auto_post=True)

    rp_salary = make_rp("Зарплата", 9_500_000, "income", "Зарплата", 5)
    rp_rent = make_rp("Аренда квартиры", 2_800_000, "expense", "Жильё", 1, pm="bank")
    rp_net = make_rp("Интернет дома", 120_000, "expense", "Интернет и связь", 12)
    rp_sub = make_rp("Подписка на кино-сервис", 59_000, "expense", "Развлечения", 15, pm="online")
    rp_loan = make_rp("Платёж по кредиту", 650_000, "expense", "Кредиты и рассрочки", 20, pm="bank")

    for back in range(11, -1, -1):
        m = add_months(month_start(today), -back)
        D = lambda day: m.replace(day=min(day, 28))  # noqa: E731
        grow = Decimal(1) + Decimal(11 - back) * Decimal("0.008")
        tx(D(5), "Зарплата", float(Decimal(9_500_000) * grow), "income", "Зарплата", recurring=rp_salary, pm="bank")
        if rnd.random() < 0.7:
            tx(D(rnd.randint(8, 25)), rnd.choice(["Проект: лендинг", "Проект: логотип", "Консультация", "Правки сайта"]),
               rnd.randint(8, 25) * 100_000, "income", "Фриланс", pm="bank")
        if rnd.random() < 0.35:
            tx(D(rnd.randint(10, 27)), "Дивиденды", rnd.randint(20, 70), "income", "Инвестиции", acc=usd, pm="bank")
        if rnd.random() < 0.15:
            tx(D(rnd.randint(3, 26)), "Подарок на день рождения", rnd.randint(2, 6) * 100_000, "income", "Подарки", pm="cash", acc=cash)

        tx(D(1), "Аренда квартиры", 2_800_000, "expense", "Жильё", recurring=rp_rent, pm="bank")
        tx(D(10), "Электричество, газ, вода", rnd.randint(430, 680) * 1000, "expense", "Коммунальные услуги", pm="online")
        tx(D(12), "Интернет дома", 120_000, "expense", "Интернет и связь", recurring=rp_net, pm="online")
        tx(D(13), "Мобильная связь", 60_000, "expense", "Интернет и связь", pm="online")
        tx(D(15), "Подписка на кино-сервис", 59_000, "expense", "Развлечения", recurring=rp_sub, pm="online")
        tx(D(15), "Курс английского", 400_000, "expense", "Образование", pm="bank")
        tx(D(20), "Платёж по кредиту", 650_000, "expense", "Кредиты и рассрочки", recurring=rp_loan, pm="bank")

        for _ in range(rnd.randint(8, 12)):
            acc, pm = rnd.choice([(card, "card"), (card, "card"), (cash, "cash")])
            tx(D(rnd.randint(1, 28)), rnd.choice(["Супермаркет", "Рынок", "Продукты на неделю", "Хлеб и молоко", "Магазин у дома"]),
               rnd.randint(80, 360) * 1000, "expense", "Продукты", acc=acc, pm=pm)
        for _ in range(rnd.randint(8, 12)):
            tx(D(rnd.randint(1, 28)), rnd.choice(["Такси", "Метро", "Бензин", "Автобус"]),
               rnd.randint(5, 70) * 1000, "expense", "Транспорт", acc=rnd.choice([cash, card]), pm="cash")
        for _ in range(rnd.randint(2, 5)):
            tx(D(rnd.randint(1, 28)), rnd.choice(["Кино", "Кафе с друзьями", "Ресторан", "Боулинг"]),
               rnd.randint(40, 220) * 1000, "expense", "Развлечения")
        for _ in range(rnd.randint(1, 3)):
            tx(D(rnd.randint(1, 28)), rnd.choice(["Одежда", "Обувь", "Электроника", "Товары для дома"]),
               rnd.randint(150, 900) * 1000, "expense", "Покупки" if rnd.random() < 0.6 else "Одежда")
        for _ in range(rnd.randint(1, 3)):
            tx(D(rnd.randint(1, 28)), rnd.choice(["Подгузники и смесь", "Детские игрушки", "Детская одежда", "Педиатр"]),
               rnd.randint(90, 420) * 1000, "expense", "Ребёнок")
        if rnd.random() < 0.6:
            tx(D(rnd.randint(1, 28)), rnd.choice(["Аптека", "Приём врача", "Анализы"]),
               rnd.randint(40, 300) * 1000, "expense", "Здоровье")
        if rnd.random() < 0.4:
            tx(D(rnd.randint(1, 28)), "Подарок родным", rnd.randint(100, 400) * 1000, "expense", "Семья")

        # переводы между своими счетами (не доходы и не расходы)
        if D(6) <= today:
            usd_amount = Decimal(100)
            uzs_amount = conv.convert(usd_amount, "USD", "UZS").quantize(Decimal("1"))
            Transfer.objects.create(from_account=card, to_account=usd, amount=uzs_amount, to_amount=usd_amount,
                                    date=D(6), note="Перевод в накопления")
        if D(7) <= today:
            Transfer.objects.create(from_account=card, to_account=cash, amount=700_000, to_amount=700_000,
                                    date=D(7), note="Снятие наличных")

    # Бюджет на текущий месяц
    b = Budget.objects.create(month=month_start(today), total_limit=9_000_000)
    for name, lim in (("Продукты", 2_400_000), ("Транспорт", 600_000), ("Развлечения", 350_000),
                      ("Покупки", 800_000), ("Здоровье", 400_000), ("Ребёнок", 700_000)):
        b.limits.create(category=_cat(name, "expense"), limit=lim)
    prev = Budget.objects.create(month=add_months(month_start(today), -1), total_limit=9_000_000)
    for name, lim in (("Продукты", 2_400_000), ("Транспорт", 600_000), ("Развлечения", 350_000)):
        prev.limits.create(category=_cat(name, "expense"), limit=lim)

    # Цели
    goals = [("Накопить на автомобиль", 120_000_000, 20, "car", "#635BFF", [3_000_000] * 9 + [1_000_000]),
             ("Резервный фонд", 30_000_000, 8, "piggy-bank", "#16A36A", [2_500_000] * 5),
             ("Отпуск у моря", 15_000_000, 4, "plane", "#FFB547", [1_800_000] * 5 + [200_000]),
             ("Купить квартиру", 450_000_000, 60, "house", "#EF5350", [4_000_000] * 10 + [1_000_000])]
    for name, target, months, icon, color, parts in goals:
        g = Goal.objects.create(name=name, target_amount=target, currency="UZS", icon=icon, color=color,
                                deadline=add_months(today, months))
        for i, amt in enumerate(parts):
            GoalContribution.objects.create(goal=g, amount=amt, date=today - timedelta(days=30 * (len(parts) - i)),
                                            note="Пополнение")
    return Transaction.objects.count()
