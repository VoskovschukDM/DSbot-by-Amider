
# DSbot by Amider — AI-помощник для настольных ролевых игр

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Discord](https://img.shields.io/badge/discord.py-slash%20commands-5865F2?logo=discord&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-OpenAI--compatible%20API-412991)
![Pillow](https://img.shields.io/badge/Pillow-обработка%20изображений-8A2BE2)

Discord-бот для настольных ролевых игр с бросками кубиков, постоянным состоянием кампании, AI-помощником ведущего для Cairn 2e, подробными логами и настраиваемой мини-игрой со скрытой раздачей изображений.

## Обзор

DSbot помогает ведущему готовить и проводить игровые сессии прямо в Discord. Бот хранит полный Campaign Packet в локальном текстовом файле, формирует структурированные промты для OpenAI-совместимого API, отделяет публичный ответ от обновлённого скрытого состояния, создаёт резервные копии и записывает подробные логи.

В репозитории также реализована мини-игра **«Бумажки»**: бот распределяет скрытые изображения между отмеченными игроками и поддерживает равномерный выбор по настраиваемым категориям.

## Основные возможности

### AI-сценарий кампании

- `/describe` описывает место, объект или ситуацию без движения часов;
- `/do` обрабатывает действие игрока, запрашивает проверки при необходимости и обновляет состояние;
- `/ask` отвечает на вопросы с учётом Campaign Packet;
- полная замена состояния после корректного ответа модели;
- автоматические резервные копии перед изменением;
- цепочка резервных моделей при ошибках провайдера;
- JSONL- и текстовые логи запросов, ответов, ошибок и обновлений;
- разбиение длинных ответов под ограничения Discord.

### Утилиты для сессии

- команды `/d20`, `/d6` и настраиваемый `/roll`;
- просмотр, полная замена и сброс состояния кампании;
- синхронизация slash-команд с тестовым сервером;
- сохранение контекста между перезапусками бота.

### Мини-игра «Бумажки»

- скрытая раздача изображений отмеченным участникам;
- равномерный выбор между категориями;
- настройка алиасов, папок, превью и размеров;
- изменение размера без растягивания;
- локальный кэш подготовленных изображений;
- spoiler-вложения, которые игрок открывает самостоятельно.

## Архитектура

```mermaid
flowchart LR
    A[Slash-команда Discord] --> B[Обработчик]
    B --> C[Загрузка Campaign Packet]
    C --> D[Формирование Warden-промта]
    D --> E[Асинхронный AI gateway]
    E --> F[Разбор публичного ответа и нового state]
    F --> G[Ответ в Discord]
    F --> H[Backup и сохранение state]
    E --> I[JSONL- и текстовые логи]
    H --> I
```

## Команды

### Кубики и кампания

| Команда | Назначение |
|---|---|
| `/d20` | Бросить один d20 |
| `/d6` | Бросить один d6 |
| `/roll` | Бросить до 20 кубиков с 2–1000 гранями |
| `/describe` | Описать видимые детали без движения часов |
| `/do` | Обработать действие игрока и обновить Campaign Packet |
| `/ask` | Задать вопрос AI-помощнику |
| `/state` | Показать текущее состояние приватно |
| `/set_state` | Полностью заменить Campaign Packet |
| `/reset_state` | Сбросить состояние к шаблону |
| `/logs_info` | Показать расположение AI-логов |

### «Бумажки»

| Команда | Назначение |
|---|---|
| `/bumazhki` | Раздать скрытые изображения отмеченным игрокам |
| `/bumazhki_show` | Показать превью доступных категорий |
| `/bumazhki_info` | Показать конфигурацию и статистику карточек |

## Стек

- **Python 3.10+**
- **discord.py** — бот и slash-команды
- **OpenAI Python client** — асинхронная работа с совместимым API
- **python-dotenv** — конфигурация окружения
- **Pillow** — подготовка и кэширование изображений
- **JSONL / текстовые файлы** — прозрачное локальное хранение состояния и логов

## Установка

### 1. Клонирование

```bash
git clone https://github.com/VoskovschukDM/DSbot-by-Amider.git
cd DSbot-by-Amider
```

### 2. Виртуальное окружение

```bash
python -m venv .venv
```

```bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

### 3. Зависимости

```bash
pip install -U discord.py python-dotenv openai pillow
```

### 4. Переменные окружения

Скопируйте `example.env` в `.env` и используйте следующие имена:

```env
DISCORD_TOKEN=your_discord_bot_token
DISCORD_GUILD_ID=your_development_server_id

OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://your-openai-compatible-provider.example/v1
OPENAI_MODEL=provider/model-name
```

`DISCORD_GUILD_ID` необязателен. При его наличии команды синхронизируются с одним сервером и обычно появляются быстрее. Без него используется глобальная синхронизация.

### 5. Запуск

```bash
python dsbot.py
```

## Жизненный цикл состояния

Текущий контекст хранится в `memory.txt` как полный Campaign Packet. От AI-ответа ожидаются две части:

1. публичный ответ для игроков;
2. раздел `FULL STATE FOR NEXT ASK` с полным состоянием для следующего запроса.

Перед заменой создаётся копия предыдущей версии в `state_backups/`. Если модель не вернула полное состояние, текущий файл не изменяется.

## Логи

Активность записывается в `ai_logs/`:

- `ai_logs.jsonl` — поток структурированных событий;
- отдельные текстовые файлы запросов, ответов и ошибок;
- записи об обновлении состояния;
- информация о выбранной модели и fallback-попытках.

Логи полезны для отладки промтов, но могут содержать пользовательский ввод и скрытые материалы кампании.

## Настройка «Бумажек»

Файл `bumazhki_config.ini` задаёт:

- каталоги исходных изображений и кэша;
- поддерживаемые расширения;
- размер и фон результата;
- порядок категорий;
- папки, алиасы и превью каждой категории.

Изображения пропорционально уменьшаются, центрируются на холсте и повторно используются из кэша, пока исходный файл не изменится.

## Структура проекта

```text
DSbot-by-Amider/
├── dsbot.py                 # Команды Discord и логика состояния
├── ai_gateway.py            # AI-клиент, fallback и логирование
├── bumazhki.py              # Мини-игра со скрытой раздачей
├── bumazhki_config.ini      # Конфигурация мини-игры
├── bumazhki_assets/         # Изображения по категориям
├── bumazhki_cache/          # Подготовленные изображения
├── memory.txt               # Текущий Campaign Packet
├── example.env              # Пример переменных окружения
└── README.md
```

Каталоги `ai_logs/` и `state_backups/` создаются автоматически.

## Что демонстрирует проект

- асинхронную интеграцию Discord и LLM API;
- prompt engineering со строгим контрактом ответа;
- извлечение и полную замену постоянного состояния;
- fallback между несколькими моделями;
- наблюдаемость через JSONL- и текстовые логи;
- обработку ограничений длины Discord-сообщений;
- конфигурационную обработку изображений и равномерную выборку категорий;
- разделение команд, AI-слоя и мини-игры по модулям.

## Конфиденциальность и безопасность

- не публикуйте `.env` и реальные токены;
- AI-логи могут содержать пользовательские промты и скрытые данные кампании;
- вместо активного `memory.txt` лучше хранить обезличенный шаблон;
- кэш, backup и runtime-логи следует исключить из Git;
- учитывайте политику конфиденциальности выбранного AI-провайдера.

## Возможные улучшения

- добавить закреплённые зависимости через `requirements.txt` или `pyproject.toml`;
- перенести состояние и логи в SQLite;
- ограничить изменение state ролью ведущего;
- добавить блокировку одновременных изменяющих команд;
- покрыть парсинг ответов и раздачу изображений тестами;
- добавить скриншоты или короткий GIF-демо.


# DSbot by Amider — AI Assistant for Tabletop RPGs

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Discord](https://img.shields.io/badge/discord.py-slash%20commands-5865F2?logo=discord&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-OpenAI--compatible%20API-412991)
![Pillow](https://img.shields.io/badge/Pillow-image%20processing-8A2BE2)

A Discord bot for tabletop role-playing sessions with dice rolling, persistent campaign state, an AI-assisted Warden workflow for Cairn 2e, detailed request logging, and a configurable hidden-card mini-game.

## Overview

DSbot helps a game master prepare and run sessions directly from Discord. The bot stores a complete Campaign Packet in a local text file, sends structured prompts to an OpenAI-compatible API, separates the public answer from the updated hidden state, creates backups, and keeps machine-readable and text logs for debugging.

The repository also contains the **Bumazhki** mini-game, which distributes spoiler-protected images to mentioned players while balancing selections across configurable categories.

## Main features

### AI-assisted campaign workflow

- `/describe` describes a location, object or situation without advancing clocks;
- `/do` resolves a player action, requests saves when needed and updates campaign state;
- `/ask` answers questions using the current Campaign Packet;
- complete state replacement after each successful AI response;
- automatic backups before state changes;
- model fallback chain for temporary provider or model failures;
- JSONL and plain-text logs for requests, responses, errors and state updates;
- safe splitting of long answers into Discord-sized messages.

### Session utilities

- `/d20`, `/d6` and configurable `/roll` commands;
- viewing, replacing and resetting campaign state;
- optional guild-specific slash-command synchronization for faster development;
- local storage of campaign context between bot restarts.

### Bumazhki mini-game

- hidden image distribution to tagged participants;
- balanced selection between categories;
- configurable aliases, folders, preview images and image dimensions;
- automatic image resizing without distortion;
- local cache for prepared images;
- spoiler attachments so each player reveals only their own card.

## Architecture

```mermaid
flowchart LR
    A[Discord slash command] --> B[Command handler]
    B --> C[Load Campaign Packet]
    C --> D[Build structured Warden prompt]
    D --> E[Async OpenAI-compatible gateway]
    E --> F[Parse public answer and next full state]
    F --> G[Send public answer to Discord]
    F --> H[Backup and save state]
    E --> I[JSONL and text logs]
    H --> I
```

## Commands

### Dice and campaign commands

| Command | Purpose |
|---|---|
| `/d20` | Roll one twenty-sided die |
| `/d6` | Roll one six-sided die |
| `/roll` | Roll up to 20 dice with 2–1000 sides |
| `/describe` | Describe visible details without advancing campaign clocks |
| `/do` | Process a player action and update the Campaign Packet |
| `/ask` | Ask the AI assistant about the current campaign |
| `/state` | Show the current state privately |
| `/set_state` | Replace the complete Campaign Packet |
| `/reset_state` | Reset state to the default template |
| `/logs_info` | Show local AI log locations |

### Bumazhki commands

| Command | Purpose |
|---|---|
| `/bumazhki` | Distribute hidden images to mentioned players |
| `/bumazhki_show` | Show available category preview images |
| `/bumazhki_info` | Show configuration and card statistics |

## Tech stack

- **Python 3.10+**
- **discord.py** — bot runtime and slash commands
- **OpenAI Python client** — asynchronous access to any compatible API
- **python-dotenv** — environment configuration
- **Pillow** — image normalization and cache generation
- **JSONL / text files** — transparent local state and logging

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/VoskovschukDM/DSbot-by-Amider.git
cd DSbot-by-Amider
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

```bash
# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -U discord.py python-dotenv openai pillow
```

### 4. Configure environment variables

Copy `example.env` to `.env` and use the following variable names:

```env
DISCORD_TOKEN=your_discord_bot_token
DISCORD_GUILD_ID=your_development_server_id

OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://your-openai-compatible-provider.example/v1
OPENAI_MODEL=provider/model-name
```

`DISCORD_GUILD_ID` is optional. When it is set, slash commands are synchronized with one server and usually appear faster during development. Without it, commands are synchronized globally.

### 5. Run

```bash
python dsbot.py
```

## Campaign state lifecycle

The current campaign context is stored in `memory.txt` as a complete Campaign Packet. AI responses are expected to contain two parts:

1. a public answer that can be shown to players;
2. a `FULL STATE FOR NEXT ASK` section containing the complete next state.

Before replacing the state, the bot writes the previous version to `state_backups/`. If the model does not return a full next state, the current state is preserved.

## Logging

AI and Discord activity is written to `ai_logs/`:

- `ai_logs.jsonl` — structured event stream;
- separate request, response and error text files;
- state-update records with the command and parsed state;
- model and fallback-attempt information.

These logs are useful for debugging prompt behavior and provider failures, but they may contain campaign text and user input.

## Bumazhki configuration

`bumazhki_config.ini` controls:

- asset and cache directories;
- supported image extensions;
- output image dimensions and background;
- category order;
- category folders, aliases and preview images.

Images are resized proportionally, centered on a fixed canvas and cached until the source file changes.

## Project structure

```text
DSbot-by-Amider/
├── dsbot.py                 # Discord bot, commands and campaign state logic
├── ai_gateway.py            # Async AI client, fallbacks and logging
├── bumazhki.py              # Hidden-card mini-game
├── bumazhki_config.ini      # Mini-game configuration
├── bumazhki_assets/         # Source images grouped by category
├── bumazhki_cache/          # Generated normalized images
├── memory.txt               # Current Campaign Packet
├── example.env              # Environment variable template
└── README.md
```

Runtime directories such as `ai_logs/` and `state_backups/` are created automatically when needed.

## Engineering highlights

This project demonstrates:

- asynchronous integration of Discord and an LLM API;
- prompt engineering with strict output contracts;
- persistent state extraction and replacement;
- fallback handling for several AI models;
- structured observability through JSONL and text logs;
- safe handling of Discord message length limits;
- configuration-driven image processing and fair category selection;
- modular separation between bot commands, AI access and mini-game logic.

## Privacy and security

- never commit `.env` or real API tokens;
- AI logs may contain user prompts, hidden campaign information and model responses;
- use an example Campaign Packet instead of publishing an active campaign state;
- exclude caches, backups and runtime logs from Git;
- review the privacy policy of the selected OpenAI-compatible provider.

## Possible improvements

- add a pinned `requirements.txt` or `pyproject.toml`;
- move state and logs to SQLite or another structured store;
- add permissions so only the game master can modify state;
- add concurrency control for simultaneous state-changing commands;
- cover prompt parsing and image distribution with automated tests;
- provide screenshots or a short demo GIF.

