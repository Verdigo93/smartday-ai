"""Ukrainian texts."""

TEXTS = {
    # calendar words
    "months": ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"],
    "months_gen": ["січ", "лют", "бер", "квіт", "трав", "черв", "лип", "серп", "вер", "жовт", "лист", "груд"],
    "wd_short": ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"],
    "wd_long": ["Понеділок", "Вівторок", "Середа", "Четвер", "П'ятниця", "Субота", "Неділя"],
    "day.today": "сьогодні",
    "day.tomorrow": "завтра",
    "at_time": " о {time}",
    "rr.daily": "щодня",
    "rr.every_n_days": "кожні {n} дн.",
    "rr.weekdays": "по буднях",
    "rr.weekends": "по вихідних",
    "rr.weekly": "щотижня: {days}",
    "rr.every_n_weeks": "кожні {n} тиж.: {days}",
    "rr.monthly": "щомісяця, {day}",
    "rr.every_n_months": "кожні {n} міс., {day}",
    "rr.day_n": "{n}-го числа",
    "rr.last_day": "в останній день",
    "rr.yearly": "щороку, {date}",
    # main menu
    "menu.day": "📅 Мій день",
    "menu.tasks": "✅ Завдання",
    "menu.rems": "⏰ Нагадування",
    "menu.lists": "🛒 Списки",
    "menu.notes": "📝 Нотатки",
    "menu.set": "⚙️ Налаштування",
    "menu.placeholder": "Напишіть завдання, напр. «завтра о 10 подзвонити»",
    "menu.title": "<b>SmartDay AI</b> · головне меню\nОберіть розділ або просто напишіть, що потрібно зробити.",
    # buttons
    "btn.back": "⬅️ Назад",
    "btn.menu": "🏠 Меню",
    "btn.done": "✅ Готово",
    "btn.reopen": "↩️ Повернути в роботу",
    "btn.s15": "+15 хв",
    "btn.s60": "+1 год",
    "btn.tomorrow": "Завтра",
    "btn.delete": "🗑 Видалити",
    "btn.yes_delete": "Так, видалити",
    "btn.cancel": "✖️ Скасувати",
    "btn.undo": "↩️ Скасувати",
    "btn.open_task": "📋 Завдання",
    "btn.new_task": "➕ Нове завдання",
    "btn.completed": "✔️ Виконані",
    "btn.date": "📅 Дата",
    "btn.category": "🏷 Категорія",
    "btn.priority": "⚡ Пріоритет",
    "btn.rename": "✏️ Назва",
    "btn.new_reminder": "➕ Нове нагадування",
    "btn.new_list": "➕ Новий список",
    "btn.add_items": "➕ Додати",
    "btn.clear_checked": "🧹 Прибрати куплене",
    "btn.share": "👥 Поділитися",
    "btn.delete_list": "🗑 Видалити список",
    "btn.leave_list": "🚪 Вийти зі списку",
    "btn.new_link": "🔄 Нове посилання",
    "btn.new_note": "➕ Нова нотатка",
    "btn.language": "🌐 Мова",
    "btn.timezone": "🕒 Часовий пояс",
    "btn.quiet": "🌙 Тихі години",
    "btn.quiet_off": "Вимкнути",
    "btn.tz_manual": "⌨️ Ввести вручну",
    "btn.no_date": "Без дати",
    "btn.no_time": "Без нагадування",
    "btn.type_time": "⌨️ Свій час",
    "btn.as_task": "✅ Завдання",
    "btn.as_reminder": "⏰ Нагадування",
    "btn.as_note": "📝 Нотатка",
    "btn.as_list": "🛒 У список",
    # onboarding
    "onb.welcome": "👋 Вітаю! Я <b>SmartDay AI</b> — ваш асистент для справ, нагадувань і списків.\n\nОберіть мову:",
    "onb.tz": "🕒 Оберіть ваш часовий пояс — так нагадування приходитимуть вчасно.",
    "onb.tz_manual": "Надішліть назву поясу (напр. <code>Europe/Kyiv</code>) або зміщення від UTC (напр. <code>+2</code>).",
    "onb.tour": (
        "✨ <b>Готово! Ось що я вмію:</b>\n\n"
        "✍️ <b>Пишіть як людині</b> — «завтра о 10 подзвонити клієнту», «кожного понеділка о 9 планірка», "
        "«через 2 години випити ліки».\n"
        "⏰ <b>Нагадування</b> з кнопками: Готово / +15 хв / +1 год / Завтра.\n"
        "🛒 <b>Списки покупок</b>, якими можна ділитися з родиною.\n"
        "📝 <b>Нотатки</b> та пересилання повідомлень — перешліть мені будь-що, і я збережу.\n"
        "🌙 <b>Тихі години</b> — вночі не турбую.\n"
        "↩️ /undo — скасувати останню дію.\n\n"
        "Спробуйте просто зараз: напишіть, що потрібно зробити 👇"
    ),
    # common
    "cancelled": "Скасовано.",
    "nothing_to_undo": "Немає дій, які можна скасувати.",
    "undone": "↩️ Скасовано: {what}",
    "deleted": "🗑 Видалено.",
    "help": (
        "<b>SmartDay AI — довідка</b>\n\n"
        "Просто напишіть повідомлення — я розпізнаю дату й час:\n"
        "• <i>завтра о 10 подзвонити клієнту</i>\n"
        "• <i>у п'ятницю ввечері забрати посилку</i>\n"
        "• <i>кожного 1-го числа оплатити інтернет</i>\n"
        "• <i>через 30 хвилин перевірити духовку</i>\n\n"
        "<b>Команди</b>\n"
        "/menu — головне меню\n/today — мій день\n/tasks — завдання\n/reminders — нагадування\n"
        "/lists — списки\n/notes — нотатки\n/settings — налаштування\n/undo — скасувати останню дію\n"
        "/cancel — перервати поточну дію\n/help — довідка"
    ),
    "undo.task_created": "створення завдання",
    "undo.task_deleted": "видалення завдання",
    "undo.task_done": "виконання завдання",
    "undo.task_reopened": "повернення завдання",
    "undo.task_edited": "зміну завдання",
    "undo.task_due": "зміну дати",
    "undo.reminder_created": "створення нагадування",
    "undo.reminder_deleted": "видалення нагадування",
    "undo.reminder_done": "позначку «готово»",
    "undo.reminder_snoozed": "відкладення",
    "undo.note_created": "створення нотатки",
    "undo.note_deleted": "видалення нотатки",
    "undo.items_added": "додавання до списку",
    "undo.item_toggled": "позначку в списку",
    "undo.item_deleted": "видалення пункту",
    "undo.items_cleared": "очищення списку",
    # errors
    "err.generic": "😕 Щось пішло не так. Спробуйте ще раз трохи пізніше.",
    "err.not_found": "Не знайдено — можливо, вже видалено.",
    "err.forbidden": "У вас немає доступу до цієї дії.",
    "err.limit": "Досягнуто ліміту записів. Видаліть щось непотрібне.",
    "err.invalid": "Некоректні дані.",
    "err.empty": "Текст порожній.",
    "err.too_long": "Занадто довгий текст (максимум {limit} символів).",
    "err.in_past": "Цей час уже минув. Оберіть пізніший.",
    "err.timezone": "Не впізнаю такий часовий пояс. Приклад: <code>Europe/Kyiv</code> або <code>+2</code>.",
    "err.time": "Не розпізнаю час. Напишіть, наприклад, <code>14:30</code>.",
    "err.invite_invalid": "Посилання-запрошення недійсне або застаріле.",
    "err.owner_cannot_leave": "Власник не може вийти зі списку — його можна лише видалити.",
    "err.slow_down": "⏳ Забагато повідомлень. Зачекайте хвилинку.",
    "err.text_only": "Я поки розумію лише текстові повідомлення.",
    # day
    "day.title": "📅 <b>{date}</b>",
    "day.progress": "Прогрес: {bar} ({done}/{total})",
    "day.tasks": "<b>Завдання</b>",
    "day.reminders": "<b>Нагадування сьогодні</b>",
    "day.empty": "На сьогодні нічого не заплановано. Напишіть, що зробити, — і я додам 🙂",
    "day.overdue": "прострочено",
    # tasks
    "tasks.title": "✅ <b>Завдання</b> · активних: {n}",
    "tasks.empty": "✅ <b>Завдання</b>\n\nПоки порожньо. Натисніть «➕ Нове завдання» або просто напишіть мені.",
    "tasks.done_title": "✔️ <b>Виконані завдання</b> · {n}",
    "tasks.ask_title": "✍️ Напишіть завдання. Можна з датою: <i>завтра о 10 подзвонити клієнту</i>",
    "tasks.ask_rename": "✏️ Нова назва завдання:",
    "tasks.created": "✅ Завдання створено: <b>{title}</b>",
    "tasks.created_due": "✅ Завдання: <b>{title}</b>\n⏰ Нагадаю {when}",
    "tasks.created_date": "✅ Завдання: <b>{title}</b> на {when}\nО котрій нагадати?",
    "tasks.card": "{prio} <b>{title}</b>\n\n🏷 {cat} · ⚡ {prio_name}\n📅 {due}\n{status}",
    "tasks.no_due": "без дати",
    "tasks.status_done": "✅ Виконано",
    "tasks.status_open": "⏳ В роботі",
    "tasks.reminder": "⏰ Нагадування: {when}",
    "tasks.confirm_delete": "Видалити завдання «{title}»?",
    "tasks.pick_cat": "Оберіть категорію:",
    "tasks.pick_prio": "Оберіть пріоритет:",
    "tasks.pick_date": "📅 Оберіть дату:",
    "tasks.pick_time": "🕒 {date} — оберіть час нагадування:",
    "tasks.type_time": "⌨️ Напишіть час, наприклад <code>14:30</code>:",
    "cat.work": "Робота", "cat.personal": "Особисте", "cat.home": "Дім", "cat.health": "Здоров'я",
    "cat.study": "Навчання", "cat.shopping": "Покупки", "cat.other": "Інше",
    "prio.3": "Високий", "prio.2": "Звичайний", "prio.1": "Низький",
    # reminders
    "rems.title": "⏰ <b>Нагадування</b> · активних: {n}",
    "rems.empty": "⏰ <b>Нагадування</b>\n\nАктивних нагадувань немає. Напишіть, наприклад: <i>завтра о 9 зателефонувати мамі</i>.",
    "rems.card": "⏰ <b>{text}</b>\n\n🕒 Наступне: {when}{repeat}",
    "rems.repeat": "\n🔁 {rule}",
    "rems.ask_text": "✍️ Про що й коли нагадати? Наприклад: <i>у п'ятницю о 18 забрати посилку</i>",
    "rems.created": "⏰ Нагадаю {when}:\n<b>{text}</b>",
    "rems.created_rule": "🔁 Нагадування створено: <b>{text}</b>\n{rule}\nПерше: {when}",
    "rems.confirm_delete": "Видалити нагадування «{text}»?",
    "rems.done": "✅ Виконано: {text}",
    "rems.snoozed": "💤 Відкладено до {when}: {text}",
    "rems.pick_date": "📅 Коли нагадати про «{text}»?",
    "rems.ampm": "🕒 Уточніть час для «{text}»:",
    # lists
    "lists.title": "🛒 <b>Списки</b>",
    "lists.default": "Покупки",
    "lists.view": "🛒 <b>{title}</b>{shared}\n{bar}\n\nНатисніть на пункт, щоб позначити.",
    "lists.view_empty": "🛒 <b>{title}</b>{shared}\n\nСписок порожній. Натисніть «➕ Додати».",
    "lists.shared": " · 👥 {n}",
    "lists.ask_items": "✍️ Що додати? Можна кілька через кому: <i>молоко, яйця, хліб</i>",
    "lists.ask_title": "✍️ Назва нового списку:",
    "lists.added": "➕ Додано в «{title}»: {items}",
    "lists.cleared": "🧹 Прибрано куплених: {n}",
    "lists.share": (
        "👥 <b>Спільний список «{title}»</b>\n\n"
        "Надішліть це посилання людині, з якою хочете ділитися списком:\n{link}\n\n"
        "Після переходу вона зможе додавати й відмічати покупки. "
        "«🔄 Нове посилання» скасує старе."
    ),
    "lists.joined": "✅ Ви приєдналися до списку «{title}».",
    "lists.already_member": "Ви вже маєте доступ до списку «{title}».",
    "lists.member_joined": "👥 Новий учасник списку «{title}»: {name}.",
    "lists.member_added": "🛒 {name} · у «{title}» додано: {items}",
    "lists.confirm_delete": "Видалити список «{title}» для всіх учасників?",
    "lists.confirm_leave": "Вийти зі списку «{title}»?",
    "lists.left": "Ви вийшли зі списку.",
    "lists.pick": "У який список додати?",
    "lists.someone": "Учасник",
    # notes
    "notes.title": "📝 <b>Нотатки</b> · {n}",
    "notes.empty": "📝 <b>Нотатки</b>\n\nПоки порожньо. Натисніть «➕ Нова нотатка» або перешліть мені будь-яке повідомлення.",
    "notes.ask": "✍️ Напишіть текст нотатки:",
    "notes.saved": "📝 Нотатку збережено.",
    "notes.card": "📝 <i>{date}</i>\n\n{text}",
    "notes.confirm_delete": "Видалити нотатку?",
    # quick add
    "quick.what": "Що зробити з цим?\n\n<i>{text}</i>",
    "quick.forwarded": "📨 Переслане повідомлення. Що з ним зробити?\n\n<i>{text}</i>",
    # settings
    "set.title": (
        "⚙️ <b>Налаштування</b>\n\n🌐 Мова: {lang}\n🕒 Часовий пояс: {tz} (зараз {now})\n🌙 Тихі години: {quiet}"
    ),
    "set.quiet_off": "вимкнено",
    "set.quiet_info": (
        "🌙 <b>Тихі години</b>\n\nУ цей час я не надсилаю нагадувань — вони прийдуть, щойно тихі години скінчаться."
    ),
    "set.lang_saved": "🌐 Мову змінено на українську.",
    "set.tz_saved": "🕒 Часовий пояс: {tz}. Зараз у вас {now}.",
    "set.quiet_saved": "🌙 Тихі години: {quiet}.",
    "lang.name": "Українська",
}
