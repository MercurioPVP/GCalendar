# Инструкция по развертыванию бота на сервере

## Требования
- Linux сервер (Ubuntu/Debian рекомендуется)
- Python 3.10 или выше
- Доступ к серверу через SSH

## Шаг 1: Подготовка сервера

```bash
# Обновляем систему
sudo apt update && sudo apt upgrade -y

# Устанавливаем Python и pip
sudo apt install python3 python3-pip python3-venv -y
```

## Шаг 2: Установка бота

```bash
# Создаём директорию для бота
mkdir -p ~/bots/gcalendar
cd ~/bots/gcalendar

# Клонируем или загружаем файлы проекта
# (скопируйте все файлы: bot.py, google_calendar.py, requirements.txt, secret.env)

# Создаём виртуальное окружение
python3 -m venv venv
source venv/bin/activate

# Устанавливаем зависимости
pip install --upgrade pip
pip install -r requirements.txt
```

## Шаг 3: Настройка

```bash
# Создаём файл secret.env (если его нет)
nano secret.env
```

Содержимое `secret.env`:
```
TELEGRAM_BOT_TOKEN=ваш_токен_от_BotFather
GOOGLE_CALENDAR_ID=primary
```

```bash
# Загрузите credentials.json для Google Calendar API
# (положите файл в ту же директорию)
```

## Шаг 4: Первый запуск и авторизация

```bash
# Первый раз запускаем вручную для авторизации в Google
source venv/bin/activate
python bot.py
```

После первого запуска появится ссылка для авторизации. Пройдите авторизацию, затем остановите бота (Ctrl+C). Будет создан файл `token.json`.

## Шаг 5: Настройка systemd (для автозапуска)

```bash
# Копируем service файл
sudo cp gcalendar-bot.service /etc/systemd/system/

# Редактируем service файл (замените пути на реальные)
sudo nano /etc/systemd/system/gcalendar-bot.service
```

Измените в файле:
- `YOUR_USERNAME` → ваше имя пользователя на сервере
- `/path/to/GCalendar` → полный путь к директории с ботом (например, `/home/username/bots/gcalendar`)
- `/path/to/venv` → полный путь к виртуальному окружению (например, `/home/username/bots/gcalendar/venv`)

```bash
# Перезагружаем systemd
sudo systemctl daemon-reload

# Включаем автозапуск
sudo systemctl enable gcalendar-bot.service

# Запускаем бота
sudo systemctl start gcalendar-bot.service

# Проверяем статус
sudo systemctl status gcalendar-bot.service

# Просмотр логов
sudo journalctl -u gcalendar-bot.service -f
```

## Шаг 6: Управление ботом

```bash
# Остановить бота
sudo systemctl stop gcalendar-bot.service

# Запустить бота
sudo systemctl start gcalendar-bot.service

# Перезапустить бота
sudo systemctl restart gcalendar-bot.service

# Посмотреть логи
sudo journalctl -u gcalendar-bot.service -n 50
sudo journalctl -u gcalendar-bot.service -f  # в реальном времени
```

## Альтернатива: Использование screen/tmux

Если не хотите использовать systemd, можно запустить в screen:

```bash
# Устанавливаем screen
sudo apt install screen -y

# Создаём новый screen сессию
screen -S gcalendar-bot

# Активируем venv и запускаем
cd ~/bots/gcalendar
source venv/bin/activate
python bot.py

# Отключаемся от screen (Ctrl+A, затем D)

# Вернуться к сессии
screen -r gcalendar-bot
```

## Обновление бота

```bash
cd ~/bots/gcalendar
source venv/bin/activate

# Обновляем код (замените файлы)
# ...

# Обновляем зависимости
pip install -r requirements.txt --upgrade

# Перезапускаем через systemd
sudo systemctl restart gcalendar-bot.service
```

## Полезные команды

```bash
# Проверить, запущен ли бот
ps aux | grep bot.py

# Посмотреть использование памяти
sudo systemctl status gcalendar-bot.service

# Очистить старые логи
sudo journalctl --vacuum-time=7d
```

## Безопасность

1. **Не коммитьте `secret.env` и `token.json` в git!**
2. Добавьте в `.gitignore`:
   ```
   secret.env
   token.json
   credentials.json
   __pycache__/
   *.pyc
   venv/
   ```
3. Установите правильные права на файлы:
   ```bash
   chmod 600 secret.env
   chmod 600 token.json
   chmod 600 credentials.json
   ```

## Настройка Webhooks (опционально)

Для продакшена рекомендуется использовать webhooks вместо polling (более эффективно и быстро).

### Вариант 1: Polling (проще, по умолчанию)

В `secret.env` ничего не меняем - polling работает "из коробки".

### Вариант 2: Webhooks (рекомендуется для продакшена)

1. **Установите nginx:**
```bash
sudo apt install nginx certbot python3-certbot-nginx -y
```

2. **Получите домен и SSL сертификат:**
```bash
# Укажите ваш домен (например, bot.yourdomain.com)
sudo certbot --nginx -d bot.yourdomain.com
```

3. **Настройте nginx:**
```bash
sudo nano /etc/nginx/sites-available/gcalendar-bot
```

Добавьте конфигурацию:
```nginx
server {
    listen 80;
    server_name bot.yourdomain.com;
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl;
    server_name bot.yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/bot.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/bot.yourdomain.com/privkey.pem;

    location /webhook {
        proxy_pass http://127.0.0.1:8443;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

```bash
# Создаём симлинк и перезапускаем nginx
sudo ln -s /etc/nginx/sites-available/gcalendar-bot /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

4. **Обновите secret.env:**
```bash
nano secret.env
```

Добавьте:
```
USE_WEBHOOK=true
WEBHOOK_URL=https://bot.yourdomain.com
WEBHOOK_PORT=8443
WEBHOOK_PATH=/webhook
```

5. **Перезапустите бота:**
```bash
sudo systemctl restart gcalendar-bot.service
```

6. **Проверьте webhook:**
```bash
# В логах должно быть "Using webhook mode"
sudo journalctl -u gcalendar-bot.service -n 20
```

### Сравнение Polling vs Webhooks

| Параметр | Polling | Webhooks |
|----------|---------|----------|
| Настройка | Простая | Требует домен + SSL |
| Скорость | Немного медленнее | Быстрее |
| Ресурсы | Постоянные запросы | Только при обновлениях |
| Для продакшена | ✅ Работает | ✅✅ Рекомендуется |

**Рекомендация:** Начните с polling, переключитесь на webhooks когда будет домен.

## Решение проблем

### Бот не запускается
- Проверьте логи: `sudo journalctl -u gcalendar-bot.service -n 100`
- Убедитесь, что все пути в service файле правильные
- Проверьте права доступа к файлам

### Ошибка авторизации Google
- Удалите `token.json` и запустите бота заново для повторной авторизации

### Бот падает
- Проверьте логи на ошибки
- Убедитесь, что все зависимости установлены
- Проверьте интернет-соединение сервера
