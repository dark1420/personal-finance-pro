CURRENCIES = [
    ("UZS", "UZS — сум"),
    ("USD", "USD — доллар США"),
    ("EUR", "EUR — евро"),
    ("RUB", "RUB — российский рубль"),
]
CURRENCY_CODES = [c for c, _ in CURRENCIES]
CURRENCY_SYMBOLS = {"UZS": "сум", "USD": "$", "EUR": "€", "RUB": "₽"}
CURRENCY_DECIMALS = {"UZS": 0, "USD": 2, "EUR": 2, "RUB": 2}

# Начальные значения курсов: 1 единица валюты = X UZS.
# Это НЕ актуальные курсы — пометка is_placeholder=True, пользователь вводит курсы вручную
# или обновляет их кнопкой (с cbu.uz, нужен интернет).
DEFAULT_RATES_UZS = {"UZS": 1, "USD": 12700, "EUR": 14800, "RUB": 155}

DATE_FORMATS = [
    ("d.m.Y", "31.12.2026"),
    ("Y-m-d", "2026-12-31"),
    ("d/m/Y", "31/12/2026"),
    ("m/d/Y", "12/31/2026"),
]
TIME_FORMATS = [("H:i", "24 часа (14:30)"), ("h:i A", "12 часов (02:30 PM)")]
WEEK_START = [(0, "Понедельник"), (6, "Воскресенье")]
THEMES = [("auto", "Как в системе"), ("light", "Светлая"), ("dark", "Тёмная")]

# Иконки Lucide, доступные для категорий и целей
ICONS = [
    "briefcase", "store", "laptop", "trending-up", "gift", "circle-plus", "shopping-basket", "bus",
    "house", "lightbulb", "heart-pulse", "graduation-cap", "shirt", "ticket", "users", "baby",
    "wifi", "shopping-bag", "landmark", "ellipsis", "car", "plane", "credit-card", "banknote",
    "coins", "phone", "utensils", "coffee", "dumbbell", "gamepad-2", "music", "book", "film",
    "fuel", "paw-print", "wrench", "stethoscope", "smartphone", "tv", "piggy-bank", "target",
    "trophy", "flag", "wallet", "sparkles", "archive", "database-backup", "calculator",
]

COLOR_PALETTE = [
    "#635BFF", "#16A36A", "#EF5350", "#FFB547", "#2D9CDB", "#9B51E0", "#F2994A", "#00B8A9",
    "#E91E63", "#795548", "#607D8B", "#8BC34A", "#FF7043", "#26A69A", "#5C6BC0", "#AB47BC",
]

INCOME_CATEGORIES = [
    ("Зарплата", "briefcase", "#16A36A"),
    ("Аванс", "banknote", "#2E9E6B"),
    ("Премия", "award", "#1FAE9A"),
    ("Подарки", "gift", "#E91E63"),
    ("Возврат долга", "hand-coins", "#4C8DF6"),
    ("Другие доходы", "circle-plus", "#8BC34A"),
    ("Бизнес", "store", "#00B8A9"),
    ("Фриланс", "laptop", "#2D9CDB"),
    ("Инвестиции", "trending-up", "#635BFF"),
]
EXPENSE_CATEGORIES = [
    ("Продукты", "shopping-basket", "#F2994A"),
    ("Кафе и доставка", "utensils", "#F2994A"),
    ("Транспорт", "bus", "#2D9CDB"),
    ("Жильё", "house", "#635BFF"),
    ("Коммунальные услуги", "lightbulb", "#FFB547"),
    ("Интернет и связь", "wifi", "#5C6BC0"),
    ("Здоровье", "heart-pulse", "#EF5350"),
    ("Красота и уход", "sparkles", "#EC6FA5"),
    ("Одежда", "shirt", "#E91E63"),
    ("Развлечения", "ticket", "#AB47BC"),
    ("Подписки", "repeat", "#7E57C2"),
    ("Образование", "graduation-cap", "#9B51E0"),
    ("Семья", "users", "#FF7043"),
    ("Ребёнок", "baby", "#26A69A"),
    ("Помощь родным", "heart-handshake", "#FF7043"),
    ("Праздники и подарки", "gift", "#E91E63"),
    ("Благотворительность", "heart", "#26A69A"),
    ("Покупки", "shopping-bag", "#795548"),
    ("Кредиты и рассрочки", "landmark", "#607D8B"),
    ("Другие расходы", "ellipsis", "#9E9E9E"),
]
# Накопления: деньги уходят со счёта, но это не расход (например, отправляете брату, чтобы он копил).
# Четвёртое значение: True, если это возврат денег обратно на счёт.
SAVING_CATEGORIES = [
    ("Брату на накопление", "piggy-bank", "#FFB547", False),
    ("Другие накопления", "coins", "#F2994A", False),
    ("Возврат из накоплений", "hand-coins", "#2D9CDB", True),
]
# Категории дохода, которые при зарплате обычно не нужны: создаются скрытыми (вернуть можно в разделе «Категории»)
HIDDEN_BY_DEFAULT = {("Бизнес", "income"), ("Фриланс", "income"), ("Инвестиции", "income")}
# Доходы, с которых работает автоотложение в цель
AUTOSAVE_INCOME = ("Зарплата", "Аванс", "Премия")
