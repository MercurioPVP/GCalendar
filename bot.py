import datetime
import logging
import os
import re
import uuid

import dateparser
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from google_calendar import create_event, get_events

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


load_dotenv("secret.env")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")
DEFAULT_DURATION_MINUTES = 60

# Настройки webhook (для продакшена)
USE_WEBHOOK = os.getenv("USE_WEBHOOK", "false").lower() == "true"
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")  # Например: https://yourdomain.com/webhook
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8443"))
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH", "/webhook")
WEBHOOK_CERT_PATH = os.getenv("WEBHOOK_CERT_PATH", "")  # Путь к сертификату (если нужен)
WEBHOOK_KEY_PATH = os.getenv("WEBHOOK_KEY_PATH", "")  # Путь к приватному ключу


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Привет! Напиши мне задачу, например:\n"
        "«Купить сегодня после работы огурцы»\n"
        "Я создам событие в твоём Google Календаре.\n\n"
        "Также доступны команды:\n"
        "/events - события на сегодня\n"
        "/events завтра - события на завтра\n"
        "/events неделя - события на неделю"
    )


def extract_duration(text: str) -> tuple[str, int]:
    """
    Извлекает длительность из текста и возвращает очищенный текст + минуты.
    """
    duration_minutes = DEFAULT_DURATION_MINUTES
    
    # Паттерны для длительности (порядок важен - сначала более специфичные)
    duration_patterns = [
        (r'в\s+течени[ие]\s+(\d+)\s*час[аов]*', 'hours'),
        (r'в\s+течени[ие]\s+(\d+)\s*минут[ы]*', 'minutes'),
        (r'на\s+(\d+)\s*час[аов]*', 'hours'),
        (r'на\s+(\d+)\s*минут[ы]*', 'minutes'),
    ]
    
    for pattern, unit in duration_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = int(match.group(1))
            if unit == 'hours':
                duration_minutes = value * 60
            else:
                duration_minutes = value
            text = text[:match.start()] + text[match.end():]
            break
    
    return text.strip(), duration_minutes


def extract_datetime_parts(text: str) -> tuple[str, str | None]:
    """
    Извлекает временную часть из текста.
    Возвращает (очищенный текст, временная строка для dateparser).
    """
    clean_text = text
    datetime_str = None
    
    # Составные паттерны (дата + время) - проверяем первыми
    composite_patterns = [
        # "завтра в 14:30", "сегодня в 18:00", "послезавтра в 9:00"
        r'((?:сегодня|завтра|послезавтра)\s+в\s+\d{1,2}[:.]\d{2})',
        # "завтра в 14", "сегодня в 18", "послезавтра в 19"
        r'((?:сегодня|завтра|послезавтра)\s+в\s+\d{1,2})(?!\d|[.:]|\s*час)',
        # "в понедельник в 10:00", "во вторник в 14:30"
        r'(в[о]?\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\s+в\s+\d{1,2}[:.]\d{2})',
        # "в понедельник в 10"
        r'(в[о]?\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье)\s+в\s+\d{1,2})(?!\d|[.:]|\s*час)',
        # "10 января в 15:00"
        r'(\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\s+в\s+\d{1,2}[:.]\d{2})',
        # "10 января в 15"
        r'(\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\s+в\s+\d{1,2})(?!\d|[.:]|\s*час)',
        # "10 января"
        r'(\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря))',
    ]
    
    # Простые паттерны (только дата или только время)
    simple_patterns = [
        # "в понедельник", "во вторник"
        r'(в[о]?\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье))',
        # "сегодня", "завтра", "послезавтра"
        r'\b(сегодня|завтра|послезавтра)\b',
        # "в 18:00", "в 10:30"
        r'(в\s+\d{1,2}[:.]\d{2})',
        # "в 18", "в 10" (без минут) - не перед "час"
        r'(в\s+\d{1,2})(?!\d|[.:]|\s*час)',
        # "после работы"
        r'(после\s+работы)',
    ]
    
    # Сначала ищем составные паттерны
    for pattern in composite_patterns:
        match = re.search(pattern, clean_text, re.IGNORECASE)
        if match:
            datetime_str = match.group(1)
            clean_text = clean_text[:match.start()] + ' ' + clean_text[match.end():]
            clean_text = ' '.join(clean_text.split()).strip()
            logger.info(f"Found composite datetime: '{datetime_str}'")
            return clean_text, datetime_str
    
    # Если составной не найден, собираем из простых
    found_parts = []
    for pattern in simple_patterns:
        match = re.search(pattern, clean_text, re.IGNORECASE)
        if match:
            found_parts.append(match.group(1))
            clean_text = clean_text[:match.start()] + ' ' + clean_text[match.end():]
    
    if found_parts:
        datetime_str = ' '.join(found_parts)
        logger.info(f"Found simple datetime parts: {found_parts} -> '{datetime_str}'")
    
    # Очищаем текст от лишних пробелов
    clean_text = ' '.join(clean_text.split()).strip()
    
    return clean_text, datetime_str


def format_duration(duration: datetime.timedelta) -> str:
    """Форматирует длительность в читаемый вид."""
    seconds = duration.seconds
    if seconds >= 3600:
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        if minutes > 0:
            return f"{hours} ч {minutes} мин"
        return f"{hours} ч"
    minutes = seconds // 60
    return f"{minutes} мин"


def format_event_preview(summary: str, start: datetime.datetime, end: datetime.datetime) -> str:
    """Форматирует предварительный просмотр события."""
    duration = end - start
    duration_str = format_duration(duration)
    
    return (
        "📋 Предварительный просмотр события:\n\n"
        f"📝 {summary}\n"
        f"📅 {start.strftime('%d.%m.%Y')}\n"
        f"⏰ {start.strftime('%H:%M')} - {end.strftime('%H:%M')} ({duration_str})"
    )


def parse_task(text: str) -> tuple[str, datetime.datetime, datetime.datetime]:
    """
    Разбор текста с извлечением времени, длительности и названия задачи.
    Примеры:
    - "Купить сегодня в 18:00 в течение 1 часа огурцы"
    - "Встреча завтра в 14:30 на 2 часа"
    - "Позвонить маме в понедельник в 10 на 15 минут"
    """
    now = datetime.datetime.now()
    original_text = text
    
    # 1. Извлекаем длительность
    text, duration_minutes = extract_duration(text)
    
    # 2. Извлекаем дату/время
    summary, datetime_str = extract_datetime_parts(text)
    
    # 3. Парсим дату/время
    start = None
    if datetime_str:
        # Обработка "после работы" -> 18:00
        if 'после работы' in datetime_str.lower():
            datetime_lower = datetime_str.lower()
            # Проверяем, есть ли указание на дату перед "после работы"
            # Паттерны для дат: "завтра", "послезавтра", "в понедельник" и т.д.
            date_patterns = [
                r'\b(завтра|послезавтра|сегодня)\b',
                r'\b(в[о]?\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье))\b',
            ]
            
            after_work_pos = datetime_lower.find('после работы')
            date_found = False
            
            # Ищем дату перед "после работы"
            for pattern in date_patterns:
                if re.search(pattern, datetime_lower[:after_work_pos], re.IGNORECASE):
                    date_found = True
                    break
            
            # Если дата есть, просто заменяем "после работы" на "в 18:00"
            # Если даты нет, добавляем "сегодня"
            if date_found:
                datetime_str = datetime_str.lower().replace('после работы', 'в 18:00')
            else:
                datetime_str = datetime_str.lower().replace('после работы', 'сегодня в 18:00')
        
        # Обработка временных выражений: утром, днём, вечером, в обед
        time_expressions = {
            r'\bутром\b': 'в 09:00',
            r'\bв\s+обед\b': 'в 13:00',
            r'\bдн[ёе]м\b': 'в 14:00',
            r'\bвечером\b': 'в 19:00',
            r'\bночью\b': 'в 23:00',
        }
        
        for pattern, replacement in time_expressions.items():
            # Проверяем, есть ли дата перед временным выражением
            datetime_lower = datetime_str.lower()
            match = re.search(pattern, datetime_lower)
            if match:
                # Проверяем, есть ли дата перед выражением
                before_expr = datetime_lower[:match.start()]
                date_patterns = [
                    r'\b(завтра|послезавтра|сегодня)\b',
                    r'\b(в[о]?\s+(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье))\b',
                    r'\b(\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря))\b',
                ]
                date_found = any(re.search(p, before_expr, re.IGNORECASE) for p in date_patterns)
                
                # Заменяем выражение, сохраняя дату если она есть
                if date_found:
                    datetime_str = re.sub(pattern, replacement, datetime_str, flags=re.IGNORECASE)
                else:
                    # Если даты нет, добавляем "сегодня"
                    datetime_str = re.sub(pattern, f'сегодня {replacement}', datetime_str, flags=re.IGNORECASE)
                break
        
        # Заменяем точку на двоеточие в времени (18.00 -> 18:00)
        datetime_str = re.sub(r'(\d{1,2})\.(\d{2})', r'\1:\2', datetime_str)
        
        # Добавляем :00 к часам без минут (в 19 -> в 19:00)
        # Ищем "в N" где N - число от 0 до 23, за которым НЕ следует двоеточие и минуты
        datetime_str = re.sub(r'в\s+(\d{1,2})(?!:\d{2})(\s|$)', r'в \1:00\2', datetime_str)
        
        logger.info(f"Parsing datetime string: '{datetime_str}'")
        
        start = dateparser.parse(
            datetime_str,
            languages=["ru"],
            settings={
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": now,
                "TIMEZONE": "Europe/Moscow",
                "RETURN_AS_TIMEZONE_AWARE": False,
            },
        )
    
    if start is None:
        # Попробуем распарсить весь текст как запасной вариант
        start = dateparser.parse(
            original_text,
            languages=["ru"],
            settings={
                "PREFER_DATES_FROM": "future",
                "RELATIVE_BASE": now,
                "TIMEZONE": "Europe/Moscow",
                "RETURN_AS_TIMEZONE_AWARE": False,
            },
        )
    
    if start is None:
        # дефолт: через час от сейчас
        start = now + datetime.timedelta(hours=1)
        logger.warning(f"Could not parse datetime, using default: {start}")
    
    # Если время не было указано (полночь), ставим текущее время
    if start.hour == 0 and start.minute == 0:
        # Проверяем, было ли время указано явно в исходном запросе
        time_pattern = r'в\s+\d{1,2}([:.]\d{2})?|после\s+работы|\d{1,2}:\d{2}'
        if not re.search(time_pattern, original_text, re.IGNORECASE):
            start = start.replace(hour=now.hour, minute=now.minute)
            logger.info(f"No time specified, using current time: {now.hour}:{now.minute:02d}")
    
    end = start + datetime.timedelta(minutes=duration_minutes)
    
    # Если название пустое, используем оригинальный текст
    if not summary:
        summary = original_text
    
    logger.info(f"Parsed: summary='{summary}', start={start}, end={end}")
    
    return summary, start, end


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    text = update.message.text.strip()
    user = update.effective_user
    logger.info("Received from %s: %s", user.id if user else "unknown", text)

    await update.message.reply_text("Анализирую задачу...")

    try:
        summary, start, end = parse_task(text)
        
        # Генерируем уникальный ID для этого события
        event_id = str(uuid.uuid4())
        
        # Сохраняем данные события в user_data
        if 'pending_events' not in context.user_data:
            context.user_data['pending_events'] = {}
        
        context.user_data['pending_events'][event_id] = {
            'summary': summary,
            'start': start,
            'end': end,
            'original_text': text,
        }
        
        # Создаём кнопки подтверждения
        keyboard = [
            [
                InlineKeyboardButton("✅ Создать", callback_data=f"confirm_{event_id}"),
                InlineKeyboardButton("❌ Отменить", callback_data=f"cancel_{event_id}"),
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        # Показываем предварительный просмотр
        preview_text = format_event_preview(summary, start, end)
        await update.message.reply_text(
            preview_text,
            reply_markup=reply_markup,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to parse task")
        await update.message.reply_text(
            "Не удалось распознать задачу. Попробуй ещё раз или используй формат:\n"
            "«Встреча завтра в 14:30 на 2 часа»"
        )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик нажатий на inline кнопки."""
    query = update.callback_query
    if not query:
        return
    
    await query.answer()
    
    data = query.data
    if not data:
        return
    
    if data.startswith("confirm_"):
        event_id = data.replace("confirm_", "")
        await handle_confirm_event(query, context, event_id)
    elif data.startswith("cancel_"):
        event_id = data.replace("cancel_", "")
        await handle_cancel_event(query, context, event_id)


async def handle_confirm_event(
    query, context: ContextTypes.DEFAULT_TYPE, event_id: str
) -> None:
    """Создаёт событие после подтверждения."""
    pending_events = context.user_data.get('pending_events', {})
    event_data = pending_events.get(event_id)
    
    if not event_data:
        await query.edit_message_text("⚠️ Событие уже было обработано или истекло.")
        return
    
    try:
        # Создаём событие
        event = create_event(
            summary=event_data['summary'],
            start_time=event_data['start'],
            end_time=event_data['end'],
            calendar_id=GOOGLE_CALENDAR_ID,
            description=f"Создано из Telegram: {event_data['original_text']}",
        )
        
        link = event.get("htmlLink", "")
        duration = event_data['end'] - event_data['start']
        duration_str = format_duration(duration)
        
        # Обновляем сообщение с подтверждением
        success_text = (
            "✅ Событие создано!\n\n"
            f"📝 {event_data['summary']}\n"
            f"📅 {event_data['start'].strftime('%d.%m.%Y')}\n"
            f"⏰ {event_data['start'].strftime('%H:%M')} - {event_data['end'].strftime('%H:%M')} ({duration_str})\n"
            f"{('🔗 ' + link) if link else ''}"
        )
        
        await query.edit_message_text(success_text)
        
        # Удаляем событие из pending
        del pending_events[event_id]
        
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to create event")
        await query.edit_message_text(
            "❌ Ошибка при создании события.\n"
            "Проверь, что настроен доступ к Google Календарю и попробуй ещё раз."
        )


async def handle_cancel_event(
    query, context: ContextTypes.DEFAULT_TYPE, event_id: str
) -> None:
    """Отменяет создание события."""
    pending_events = context.user_data.get('pending_events', {})
    
    if event_id in pending_events:
        del pending_events[event_id]
    
    await query.edit_message_text("❌ Создание события отменено.")


def parse_datetime_from_event_command(text: str) -> tuple[datetime.datetime, datetime.datetime]:
    """
    Парсит период из команды /events.
    Примеры: /events, /events завтра, /events неделя
    """
    now = datetime.datetime.now()
    start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Убираем команду /events и лишние пробелы
    text = text.lower().strip()
    text = re.sub(r'^/events\s*', '', text).strip()
    
    if not text or text == 'сегодня':
        # События на сегодня
        start_time = start_of_today
        end_time = start_of_today + datetime.timedelta(days=1)
    elif text == 'завтра':
        # События на завтра
        start_time = start_of_today + datetime.timedelta(days=1)
        end_time = start_time + datetime.timedelta(days=1)
    elif text == 'неделя':
        # События на неделю вперёд
        start_time = start_of_today
        end_time = start_of_today + datetime.timedelta(days=7)
    else:
        # Пробуем распарсить как дату через dateparser
        parsed_date = dateparser.parse(text, languages=["ru"], settings={
            "PREFER_DATES_FROM": "future",
            "RELATIVE_BASE": now,
            "TIMEZONE": "Europe/Moscow",
            "RETURN_AS_TIMEZONE_AWARE": False,
        })
        
        if parsed_date:
            start_time = parsed_date.replace(hour=0, minute=0, second=0, microsecond=0)
            end_time = start_time + datetime.timedelta(days=1)
        else:
            # По умолчанию - сегодня
            start_time = start_of_today
            end_time = start_of_today + datetime.timedelta(days=1)
    
    return start_time, end_time


def format_event_for_list(event: dict) -> str:
    """Форматирует одно событие для списка."""
    import pytz
    
    summary = event.get('summary', 'Без названия')
    moscow_tz = pytz.timezone("Europe/Moscow")
    
    # Парсим время начала
    start = event.get('start', {})
    if 'dateTime' in start:
        # Событие с временем - парсим ISO формат
        start_dt_str = start['dateTime']
        # Обрабатываем разные форматы: с Z, с +00:00, без timezone
        if start_dt_str.endswith('Z'):
            start_dt = datetime.datetime.fromisoformat(start_dt_str.replace('Z', '+00:00'))
        else:
            try:
                start_dt = datetime.datetime.fromisoformat(start_dt_str)
            except ValueError:
                # Если не ISO формат, пробуем другой парсинг
                start_dt = datetime.datetime.strptime(start_dt_str, '%Y-%m-%dT%H:%M:%S%z')
        
        # Конвертируем в московское время
        if start_dt.tzinfo is None:
            start_dt = pytz.UTC.localize(start_dt)
        start_dt_moscow = start_dt.astimezone(moscow_tz)
        start_str = start_dt_moscow.strftime('%d.%m.%Y %H:%M')
        
        # Парсим время окончания
        end = event.get('end', {})
        if 'dateTime' in end:
            end_dt_str = end['dateTime']
            if end_dt_str.endswith('Z'):
                end_dt = datetime.datetime.fromisoformat(end_dt_str.replace('Z', '+00:00'))
            else:
                try:
                    end_dt = datetime.datetime.fromisoformat(end_dt_str)
                except ValueError:
                    end_dt = datetime.datetime.strptime(end_dt_str, '%Y-%m-%dT%H:%M:%S%z')
            
            if end_dt.tzinfo is None:
                end_dt = pytz.UTC.localize(end_dt)
            end_dt_moscow = end_dt.astimezone(moscow_tz)
            time_range = f"{start_dt_moscow.strftime('%H:%M')} - {end_dt_moscow.strftime('%H:%M')}"
        else:
            time_range = ""
        
        return f"• {summary}\n  📅 {start_dt_moscow.strftime('%d.%m.%Y')} ⏰ {time_range}"
        
    elif 'date' in start:
        # Целодневное событие
        start_date = datetime.datetime.strptime(start['date'], '%Y-%m-%d')
        start_str = start_date.strftime('%d.%m.%Y')
        return f"• {summary}\n  📅 {start_str} (весь день)"
    else:
        return f"• {summary}\n  📅 Время не указано"


async def handle_events_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Обработчик команды /events."""
    if not update.message:
        return
    
    text = update.message.text or ""
    user = update.effective_user
    logger.info("Events command from %s: %s", user.id if user else "unknown", text)
    
    try:
        # Определяем период
        start_time, end_time = parse_datetime_from_event_command(text)
        
        # Получаем события
        events = get_events(
            start_time=start_time,
            end_time=end_time,
            calendar_id=GOOGLE_CALENDAR_ID,
            max_results=20,
        )
        
        if not events:
            # Определяем период для сообщения
            if 'завтра' in text.lower():
                period_str = "на завтра"
            elif 'неделя' in text.lower():
                period_str = "на неделю"
            else:
                period_str = "на сегодня"
            
            await update.message.reply_text(
                f"📅 Нет событий {period_str}."
            )
            return
        
        # Формируем список событий
        events_text = f"📅 События {start_time.strftime('%d.%m.%Y')}"
        if end_time - start_time > datetime.timedelta(days=1):
            events_text += f" - {end_time.strftime('%d.%m.%Y')}"
        events_text += ":\n\n"
        
        for i, event in enumerate(events, 1):
            events_text += format_event_for_list(event)
            if i < len(events):
                events_text += "\n\n"
        
        # Разбиваем на части, если сообщение слишком длинное (Telegram лимит 4096 символов)
        max_length = 4000
        if len(events_text) > max_length:
            # Разбиваем по событиям
            parts = events_text.split('\n\n')
            current_part = f"📅 События {start_time.strftime('%d.%m.%Y')}"
            if end_time - start_time > datetime.timedelta(days=1):
                current_part += f" - {end_time.strftime('%d.%m.%Y')}"
            current_part += ":\n\n"
            
            for part in parts:
                if len(current_part) + len(part) + 2 > max_length:
                    await update.message.reply_text(current_part)
                    current_part = part + "\n\n"
                else:
                    current_part += part + "\n\n"
            
            if current_part.strip():
                await update.message.reply_text(current_part.strip())
        else:
            await update.message.reply_text(events_text)
            
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to get events")
        await update.message.reply_text(
            "❌ Ошибка при получении событий.\n"
            "Проверь, что настроен доступ к Google Календарю."
        )


async def post_init(app) -> None:
    """Выполняется после инициализации приложения."""
    logger.info("Bot application initialized")


async def post_shutdown(app) -> None:
    """Выполняется при завершении работы приложения."""
    logger.info("Bot application shutting down")


async def main() -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError(
            "Не найден TELEGRAM_BOT_TOKEN в переменных окружения. "
            "Создай файл .env и задай TELEGRAM_BOT_TOKEN=..."
        )

    app = (
        ApplicationBuilder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("events", handle_events_command))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Starting bot...")
    
    if USE_WEBHOOK and WEBHOOK_URL:
        # Используем webhook для продакшена
        logger.info(f"Using webhook mode: {WEBHOOK_URL}{WEBHOOK_PATH}")
        
        if not WEBHOOK_URL.startswith("https://"):
            logger.warning("Webhook URL should use HTTPS! Telegram requires secure connection.")
        
        async with app:
            await app.start()
            
            # Настраиваем webhook (для HTTPS нужен reverse proxy типа nginx)
            await app.bot.set_webhook(
                url=f"{WEBHOOK_URL}{WEBHOOK_PATH}",
                allowed_updates=["message", "callback_query"],
                drop_pending_updates=True,
            )
            
            # Запускаем webhook сервер (слушаем на localhost, SSL через nginx)
            await app.updater.start_webhook(
                listen="127.0.0.1",  # Только localhost, HTTPS через nginx
                port=WEBHOOK_PORT,
                url_path=WEBHOOK_PATH,
                webhook_url=WEBHOOK_URL,
            )
            
            logger.info(f"Webhook server started on http://127.0.0.1:{WEBHOOK_PORT}{WEBHOOK_PATH}")
            logger.info("Make sure nginx is configured to proxy requests to this port.")
            # Ожидаем остановки
            await app.stop()
    else:
        # Используем polling для разработки/тестирования
        logger.info("Using polling mode")
        
        async with app:
            await app.start()
            await app.updater.start_polling(
                allowed_updates=["message", "callback_query"],
                drop_pending_updates=True,  # Игнорируем обновления, пока бот был офлайн
            )
            
            logger.info("Polling started. Press Ctrl+C to stop.")
            # Ожидаем остановки
            await app.stop()


if __name__ == "__main__":
    import asyncio
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        raise

