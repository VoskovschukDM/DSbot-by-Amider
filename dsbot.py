
import os
import random
import re
from datetime import datetime
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from bumazhki import setup_bumazhki_commands

from ai_gateway import (
    LOG_DIR,
    LOG_JSONL_FILE,
    append_jsonl,
    call_ai,
    get_ai_debug_info,
    make_log_id,
    write_text_log,
)

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
DISCORD_GUILD_ID = os.getenv("DISCORD_GUILD_ID")

STATE_FILE = BASE_DIR / "memory.txt"
STATE_BACKUP_DIR = BASE_DIR / "state_backups"

if not DISCORD_TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN в .env")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)

DEFAULT_STATE = """[CAMPAIGN PACKET v1]

1. ПРАВИЛА СТОЛА:
   Система: Cairn 2e.
   Ты помощник Warden.
   Не веди по заранее заданному сюжету.
   Реагируй на действия игроков через последствия, опасности, ресурсы, фракции и часы.
   Не отменяй установленные факты.
   Не решай за персонажей.
   Не добавляй к действиям игроков лишние условия, которых они не заявляли.
   Броски нужны только при риске, давлении, опасности или неопределённости.
   Для saves: d20 ≤ значение характеристики = успех.
   Если бросков несколько, “частичный успех” означает, что часть бросков успешна, а часть провалена.
   Если броски ещё не сделаны, не описывай окончательный исход сцены. Только запроси броски и обозначь ставки.
   Команда /describe не двигает часы и не продвигает фракции. Она только описывает очевидное.
   Часы двигаются только тогда, когда это адекватно фикшену: прошло время, поднят шум, случился провал или частичный успех, игроки промедлили, угроза получила возможность действовать, или команда прямо описывает событие, которое должно сдвинуть часы.
   Не двигай часы автоматически при каждом ответе. Всегда объясняй скрытую причину движения часов в разделе “Скрытая реакция мира”.

2. ПЕРСОНАЖИ:
   Пока не заданы.

3. ТЕКУЩАЯ СЦЕНА:
   Пока не задана.

4. ИЗВЕСТНЫЕ ФАКТЫ:
   Пока нет.

5. СКРЫТОЕ ДЛЯ ИГРОКОВ:
   Пока нет.

6. ФРАКЦИИ И НАМЕРЕНИЯ:
   Пока нет.

7. ОТКРЫТЫЕ ВОПРОСЫ:
   Пока нет.

8. ПОСЛЕДНИЕ СОБЫТИЯ:
   Пока нет.
"""


def normalize_state_text(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^/ask\s+question:\s*", "", text, flags=re.IGNORECASE).strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    return text


def inject_clock_rules_into_state(state: str) -> str:
    state = normalize_state_text(state)
    rules_to_add = [
        "   Команда /describe не двигает часы и не продвигает фракции. Она только описывает очевидное.",
        "   Часы двигаются только тогда, когда это адекватно фикшену: прошло время, поднят шум, случился провал или частичный успех, игроки промедлили, угроза получила возможность действовать, или команда прямо описывает событие, которое должно сдвинуть часы.",
        "   Не двигай часы автоматически при каждом ответе. Всегда объясняй скрытую причину движения часов в разделе “Скрытая реакция мира”.",
    ]
    if "/describe не двигает часы" in state or "Команда /describe не двигает часы" in state:
        return state
    marker = "\n2. ПЕРСОНАЖИ:"
    if marker in state:
        return state.replace(marker, "\n" + "\n".join(rules_to_add) + marker, 1)
    return state + "\n\n" + "\n".join(rules_to_add)


def load_campaign_state() -> str:
    if not STATE_FILE.exists():
        STATE_FILE.write_text(DEFAULT_STATE, encoding="utf-8")
        return DEFAULT_STATE
    text = normalize_state_text(STATE_FILE.read_text(encoding="utf-8"))
    if not text:
        STATE_FILE.write_text(DEFAULT_STATE, encoding="utf-8")
        return DEFAULT_STATE
    return inject_clock_rules_into_state(text)


def backup_campaign_state(old_state: str) -> None:
    try:
        STATE_BACKUP_DIR.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        (STATE_BACKUP_DIR / f"memory_{timestamp}.txt").write_text(old_state, encoding="utf-8")
    except Exception as e:
        print(f"Не удалось сделать backup state: {type(e).__name__}: {e}")


def save_campaign_state(new_state: str) -> None:
    new_state = inject_clock_rules_into_state(normalize_state_text(new_state))
    if not new_state:
        raise ValueError("Нельзя сохранить пустой campaign state")
    old_state = load_campaign_state()
    backup_campaign_state(old_state)
    STATE_FILE.write_text(new_state, encoding="utf-8")


def extract_next_state(answer: str) -> tuple[str, str | None]:
    pattern = r"(?im)^\s*(?:\d+\.\s*)?FULL STATE FOR NEXT ASK\s*:?\s*$"
    match = re.search(pattern, answer)
    if not match:
        return answer.strip(), None
    public_answer = answer[:match.start()].strip()
    new_state = normalize_state_text(answer[match.end():].strip())
    return public_answer, new_state


def log_discord_command(interaction: discord.Interaction, command_name: str, command_text: str) -> None:
    append_jsonl({
        "type": "discord_command",
        "time": datetime.now().isoformat(timespec="seconds"),
        "guild_id": interaction.guild_id,
        "channel_id": interaction.channel_id,
        "user_id": interaction.user.id,
        "user_name": str(interaction.user),
        "command": command_name,
        "text": command_text,
    })


def log_state_update(command_name: str, command_text: str, public_answer: str, new_state: str | None) -> None:
    log_id = make_log_id(f"{command_name}_state_update")
    entry = {
        "type": "state_update",
        "time": datetime.now().isoformat(timespec="seconds"),
        "log_id": log_id,
        "command": command_name,
        "command_text": command_text,
        "state_updated": bool(new_state),
        "public_answer": public_answer,
        "new_state": new_state,
    }
    append_jsonl(entry)
    write_text_log(
        f"{log_id}.txt",
        "STATE UPDATE RESULT\n"
        f"TIME: {entry['time']}\n"
        f"COMMAND: /{command_name}\n"
        f"COMMAND_TEXT: {command_text}\n"
        f"STATE_UPDATED: {bool(new_state)}\n\n"
        "PUBLIC ANSWER:\n"
        f"{public_answer}\n\n"
        "NEW STATE:\n"
        f"{new_state or 'NO STATE RETURNED'}\n",
    )


def split_discord_message(text: str, limit: int = 1900) -> list[str]:
    if not text:
        return ["Пустой ответ."]
    if len(text) <= limit:
        return [text]
    parts = []
    current = ""
    for paragraph in text.split("\n"):
        if len(paragraph) > limit:
            if current:
                parts.append(current)
                current = ""
            for i in range(0, len(paragraph), limit):
                parts.append(paragraph[i:i + limit])
            continue
        if len(current) + len(paragraph) + 1 > limit:
            if current:
                parts.append(current)
            current = paragraph
        else:
            current += ("\n" if current else "") + paragraph
    if current:
        parts.append(current)
    return parts


def build_warden_prompt(command_name: str, command_text: str, current_state: str) -> str:
    command_name = command_name.strip().lower()
    command_text = command_text.strip()

    if command_name == "describe":
        command_block = (
            "[КОМАНДА WARDEN]\n"
            f"/describe {command_text}\n\n"
            "[ЗАДАЧА]\n"
            "Опиши указанное место, объект, существо или ситуацию как Warden. "
            "Дай игрокам только то, что они могут увидеть, услышать, почувствовать или логически понять. "
            "Команда /describe НЕ ДВИГАЕТ ЧАСЫ, не продвигает фракции, не запускает скрытые действия мира и не ухудшает ситуацию сама по себе. "
            "Она может только уточнить описание, добавить очевидные сенсорные детали, прояснить текущую сцену или зафиксировать, что игроки теперь что-то заметили. "
            "Если обновляешь state после /describe, сохрани значения всех часов без изменений."
        )
    elif command_name == "do":
        command_block = (
            "[НОВОЕ ДЕЙСТВИЕ ИГРОКОВ]\n"
            f"{command_text}\n\n"
            "[ЗАДАЧА]\n"
            "Разбери действие игроков как Warden. "
            "Если бросок уже указан, учитывай его. "
            "Если броска нет, но есть риск, давление, опасность или неопределённость — запроси save и обозначь ставки. "
            "Если бросок не нужен, сразу опиши очевидные последствия. "
            "После ответа обнови state. "
            "Часы двигай только если действие реально даёт миру повод сдвинуться: прошло значимое время, возник шум, провал или частичный успех создал осложнение, игроки промедлили, фракция получила окно для действия, или действие прямо затрагивает угрозу/фракцию. "
            "Если часы двигаются, объясни в скрытой реакции, почему именно эти часы и на сколько."
        )
    elif command_name == "ask":
        command_block = (
            "[ВОПРОС WARDEN]\n"
            f"{command_text}\n\n"
            "[ЗАДАЧА]\n"
            "Ответь как помощник Warden, используя текущий Campaign Packet. "
            "Команда /ask не двигает часы сама по себе, если пользователь только задаёт вопрос о состоянии, правилах или интерпретации. "
            "Если вопрос одновременно описывает новое событие мира, двигай часы только при явной фикшен-причине."
        )
    else:
        command_block = (
            "[КОМАНДА]\n"
            f"/{command_name} {command_text}\n\n"
            "[ЗАДАЧА]\n"
            "Ответь как Warden и обнови state, если состояние мира изменилось. "
            "Часы двигай только при адекватной фикшен-причине."
        )

    return f"""
[CURRENT CAMPAIGN STATE]
{current_state}

{command_block}

[ОБЯЗАТЕЛЬНЫЕ ПРАВИЛА ОТВЕТА]
Отвечай как Warden для Cairn 2e.
Не веди по заранее заданному сюжету.
Не отменяй установленные факты.
Не решай за персонажей.
Не добавляй к действиям игроков лишние условия, которых они не заявляли.
Скрытую информацию не раскрывай игрокам напрямую.
Броски нужны только при риске, давлении, опасности или неопределённости.
Если исход зависит от save, не описывай окончательный результат до броска.
Если бросок уже указан пользователем, можешь описать результат согласно правилам state.

[ПРАВИЛА ЧАСОВ]
1. /describe никогда не двигает часы и не продвигает фракции.
2. /ask обычно не двигает часы, если это просто вопрос.
3. /do может двигать часы, но только при понятной фикшен-причине.
4. Не двигай часы автоматически “для динамики”.
5. Не двигай несколько часов сразу без сильной причины.
6. Не увеличивай часы больше чем на 1 сегмент за одно обычное действие, если только в fiction не произошёл крупный скачок.
7. Если часы не двигаются, так и напиши в “Скрытая реакция мира”: “Часы не двигаются: причина”.
8. Если часы двигаются, укажи: какие часы, было → стало, и почему.

Формат ответа строго такой:

1. ЧТО ОЧЕВИДНО ПРОИСХОДИТ:
Коротко опиши то, что персонажи видят, слышат или понимают прямо сейчас.

2. НУЖНЫ ЛИ БРОСКИ:
Скажи, нужны ли броски.
Если да, укажи:
- кто бросает;
- какую характеристику;
- почему именно этот save;
- что поставлено на карту.

3. СТАВКИ ИЛИ ПОСЛЕДСТВИЯ:
Если броски ещё не сделаны — опиши ставки.
Если броски уже сделаны — опиши последствия результата.

4. СКРЫТАЯ РЕАКЦИЯ МИРА:
Коротко скажи, что меняется за кулисами.
Обязательно укажи, двигаются ли часы.
Если часы двигаются: какие часы, было → стало, причина.
Если часы не двигаются: коротко объясни почему.
Не раскрывай скрытое игрокам напрямую.

FULL STATE FOR NEXT ASK:
После этой строки выдай полный обновлённый Campaign Packet.
Это должна быть полная замена текущего состояния, а не список изменений.
Обязательно сохрани разделы:
1. Правила стола
2. Персонажи
3. Текущая сцена
4. Известные факты
5. Скрытое для игроков
6. Фракции и намерения
7. Открытые вопросы
8. Последние события

Не удаляй неизменившиеся факты.
Не сокращай скрытую информацию.
Не пиши только дельту.
Не заворачивай FULL STATE в code block.
Для /describe сохрани все значения часов без изменений.
""".strip()


async def process_warden_command(interaction: discord.Interaction, command_name: str, command_text: str) -> None:
    try:
        await interaction.response.defer(thinking=True)
    except discord.NotFound:
        print("Discord interaction expired. Отправь команду заново.")
        return
    try:
        log_discord_command(interaction, command_name, command_text)
        current_state = load_campaign_state()
        prompt = build_warden_prompt(command_name, command_text, current_state)
        raw_answer = await call_ai(prompt=prompt, command_name=command_name, command_text=command_text, max_tokens=2500)
        public_answer, new_state = extract_next_state(raw_answer)
        log_state_update(command_name, command_text, public_answer, new_state)
        if new_state:
            save_campaign_state(new_state)
            public_answer = public_answer.strip()
            public_answer = public_answer + "\n\n✅ State обновлён." if public_answer else "✅ State обновлён."
        else:
            public_answer = raw_answer.strip() + "\n\n⚠️ Модель не вернула `FULL STATE FOR NEXT ASK`, поэтому state не был обновлён."
        for part in split_discord_message(public_answer):
            await interaction.followup.send(part, allowed_mentions=discord.AllowedMentions.none())
    except Exception as e:
        error_text = f"Ошибка: {type(e).__name__}: {e}"
        print(error_text)
        try:
            await interaction.followup.send(error_text, ephemeral=True)
        except Exception:
            print("Не удалось отправить ошибку в Discord.")


@bot.event
async def setup_hook():
    command_names = [command.name for command in bot.tree.get_commands()]
    print("Slash-команды в коде:", command_names)

    if DISCORD_GUILD_ID:
        guild = discord.Object(id=int(DISCORD_GUILD_ID))

        # Копируем все global tree команды в конкретный сервер и синхронизируем.
        # Для тестового сервера это появляется почти сразу.
        bot.tree.copy_global_to(guild=guild)
        synced = await bot.tree.sync(guild=guild)

        print(f"Slash-команды синхронизированы с сервером {DISCORD_GUILD_ID}:")
        print([command.name for command in synced])
    else:
        synced = await bot.tree.sync()

        print("Slash-команды синхронизированы глобально.")
        print("Глобальные команды могут появляться не сразу.")
        print([command.name for command in synced])


@bot.event
async def on_ready():
    ai_info = get_ai_debug_info()
    print(f"Бот запущен как {bot.user}")
    print(f"OPENAI_BASE_URL: {ai_info['OPENAI_BASE_URL']}")
    print(f"OPENAI_MODEL: {ai_info['OPENAI_MODEL']}")
    print(f"FALLBACK_MODELS: {ai_info['FALLBACK_MODELS']}")
    print(f"STATE_FILE: {STATE_FILE}")
    print(f"LOG_DIR: {LOG_DIR}")


@bot.tree.command(name="d20", description="Бросить d20")
async def d20(interaction: discord.Interaction):
    result = random.randint(1, 20)
    await interaction.response.send_message(f"🎲 d20: **{result}**")


@bot.tree.command(name="d6", description="Бросить d6")
async def d6(interaction: discord.Interaction):
    result = random.randint(1, 6)
    await interaction.response.send_message(f"🎲 d6: **{result}**")


@bot.tree.command(name="roll", description="Бросить кубики")
@app_commands.describe(sides="Сколько граней у кубика", count="Сколько кубиков бросить")
async def roll(interaction: discord.Interaction, sides: app_commands.Range[int, 2, 1000], count: app_commands.Range[int, 1, 20] = 1):
    rolls = [random.randint(1, sides) for _ in range(count)]
    total = sum(rolls)
    rolls_text = " + ".join(str(x) for x in rolls)
    await interaction.response.send_message(f"🎲 {count}d{sides}: {rolls_text} = **{total}**")


@bot.tree.command(name="describe", description="Описать место, объект или ситуацию как Warden")
@app_commands.describe(text="Что описать, например: чёрный лес")
async def describe(interaction: discord.Interaction, text: str):
    await process_warden_command(interaction, "describe", text)


@bot.tree.command(name="do", description="Обработать действие игроков и обновить state")
@app_commands.describe(action="Действие, например: Игрок 1 атаковал топором с роллом STR 14")
async def do_action(interaction: discord.Interaction, action: str):
    await process_warden_command(interaction, "do", action)


@bot.tree.command(name="ask", description="Спросить что-то у AI")
@app_commands.describe(question="Вопрос")
async def ask(interaction: discord.Interaction, question: str):
    await process_warden_command(interaction, "ask", question)


@bot.tree.command(name="state", description="Показать текущий campaign state")
async def state(interaction: discord.Interaction):
    try:
        await interaction.response.defer(ephemeral=True, thinking=True)
        current_state = load_campaign_state()
        for part in split_discord_message(current_state):
            await interaction.followup.send(part, ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"Ошибка: {type(e).__name__}: {e}", ephemeral=True)


@bot.tree.command(name="set_state", description="Полностью заменить campaign state")
@app_commands.describe(text="Новый полный Campaign Packet")
async def set_state(interaction: discord.Interaction, text: str):
    try:
        save_campaign_state(text)
        await interaction.response.send_message("✅ Campaign state заменён.", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {type(e).__name__}: {e}", ephemeral=True)


@bot.tree.command(name="reset_state", description="Сбросить campaign state на пустой шаблон")
async def reset_state(interaction: discord.Interaction):
    try:
        old_state = load_campaign_state()
        backup_campaign_state(old_state)
        STATE_FILE.write_text(DEFAULT_STATE, encoding="utf-8")
        await interaction.response.send_message("🧹 Campaign state сброшен на шаблон.", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Ошибка: {type(e).__name__}: {e}", ephemeral=True)


@bot.tree.command(name="logs_info", description="Показать, где лежат AI-логи")
async def logs_info(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"Логи пишутся в:\n`{LOG_DIR}`\n\nJSONL:\n`{LOG_JSONL_FILE}`",
        ephemeral=True,
    )


setup_bumazhki_commands(bot, BASE_DIR)

bot.run(DISCORD_TOKEN)
