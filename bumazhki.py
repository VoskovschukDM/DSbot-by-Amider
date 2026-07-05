from __future__ import annotations

import configparser
import random
import re
from dataclasses import dataclass
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image

CONFIG_FILE_NAME = "bumazhki_config.ini"


@dataclass(frozen=True)
class BumazhkiCategory:
    name: str
    folder: str
    show_image: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class BumazhkiConfig:
    config_path: Path
    assets_dir: Path
    cache_dir: Path
    image_extensions: set[str]
    image_size: tuple[int, int]
    image_background: tuple[int, int, int]
    categories: tuple[BumazhkiCategory, ...]
    all_aliases: tuple[str, ...]

    @property
    def category_names(self) -> list[str]:
        return [category.name for category in self.categories]

    @property
    def show_image_names(self) -> list[str]:
        return [category.show_image for category in self.categories if category.show_image]


def _parse_csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _parse_rgb(value: str) -> tuple[int, int, int]:
    parts = _parse_csv(value)
    if len(parts) != 3:
        raise ValueError("background_rgb должен содержать 3 числа: R, G, B")

    rgb = tuple(int(part) for part in parts)
    if any(component < 0 or component > 255 for component in rgb):
        raise ValueError("background_rgb должен содержать числа от 0 до 255")

    return rgb  # type: ignore[return-value]


def _resolve_path(base_dir: Path, raw_path: str) -> Path:
    path = Path(raw_path.strip()).expanduser()
    if path.is_absolute():
        return path
    return base_dir / path


def load_bumazhki_config(base_dir: Path | str | None = None) -> BumazhkiConfig:
    """
    Загружает настройки игры из `bumazhki_config.ini`.

    Файл конфига должен лежать рядом с основным файлом бота, если в setup_bumazhki_commands
    передаётся BASE_DIR. Все пути в конфиге можно задавать относительно BASE_DIR.
    """
    resolved_base_dir = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent
    config_path = resolved_base_dir / CONFIG_FILE_NAME

    if not config_path.exists():
        raise FileNotFoundError(
            f"Не найден файл настроек `{config_path}`. "
            f"Положи `{CONFIG_FILE_NAME}` рядом с основным файлом бота."
        )

    parser = configparser.ConfigParser(interpolation=None)
    parser.read(config_path, encoding="utf-8")

    if "paths" not in parser:
        raise ValueError("В bumazhki_config.ini не найден раздел [paths]")
    if "images" not in parser:
        raise ValueError("В bumazhki_config.ini не найден раздел [images]")
    if "categories" not in parser:
        raise ValueError("В bumazhki_config.ini не найден раздел [categories]")

    assets_dir = _resolve_path(resolved_base_dir, parser.get("paths", "assets_dir"))
    cache_dir = _resolve_path(resolved_base_dir, parser.get("paths", "cache_dir"))

    image_extensions = {
        extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        for extension in _parse_csv(parser.get("images", "extensions"))
    }

    image_width = parser.getint("images", "width")
    image_height = parser.getint("images", "height")
    if image_width <= 0 or image_height <= 0:
        raise ValueError("width и height в [images] должны быть больше 0")

    image_background = _parse_rgb(parser.get("images", "background_rgb"))

    category_order = _parse_csv(parser.get("categories", "order"))
    if not category_order:
        raise ValueError("В [categories] поле order не должно быть пустым")

    categories: list[BumazhkiCategory] = []
    for category_name in category_order:
        section_name = f"category.{category_name}"
        if section_name not in parser:
            raise ValueError(f"В bumazhki_config.ini не найден раздел [{section_name}]")

        section = parser[section_name]
        folder = section.get("folder", fallback=category_name).strip()
        show_image = section.get("show_image", fallback=f"{category_name}.png").strip()
        aliases = tuple(_parse_csv(section.get("aliases", fallback=category_name)))

        categories.append(
            BumazhkiCategory(
                name=category_name,
                folder=folder,
                show_image=show_image,
                aliases=aliases,
            )
        )

    all_aliases = tuple(_parse_csv(parser.get("categories", "all_aliases", fallback="all")))

    return BumazhkiConfig(
        config_path=config_path,
        assets_dir=assets_dir,
        cache_dir=cache_dir,
        image_extensions=image_extensions,
        image_size=(image_width, image_height),
        image_background=image_background,
        categories=tuple(categories),
        all_aliases=all_aliases,
    )


def setup_bumazhki_commands(bot: commands.Bot, base_dir: Path | str | None = None) -> None:
    """
    Регистрирует slash-команды игры «Бумажки»:
    - /bumazhki
    - /bumazhki_show
    - /bumazhki_info

    Пути, категории, алиасы, show-картинки, расширения и параметры подготовки изображений
    берутся из файла `bumazhki_config.ini`.
    """
    config = load_bumazhki_config(base_dir)

    category_map: dict[str, list[BumazhkiCategory]] = {}
    for alias in config.all_aliases:
        category_map[alias.lower()] = list(config.categories)
    for category in config.categories:
        category_map[category.name.lower()] = [category]
        for alias in category.aliases:
            category_map[alias.lower()] = [category]

    def get_categories(category: str = "all") -> list[BumazhkiCategory]:
        normalized_category = category.lower().strip()
        return category_map.get(normalized_category, list(config.categories))

    def get_bumazhki_cards_by_category(category: str = "all") -> dict[str, list[Path]]:
        """
        Возвращает картинки, сгруппированные по категориям.
        Для `all` каждая категория остаётся отдельной, чтобы раздача была равномерной.
        """
        cards_by_category: dict[str, list[Path]] = {}

        for category_settings in get_categories(category):
            path = config.assets_dir / category_settings.folder
            cards: list[Path] = []

            if path.exists():
                for file in path.iterdir():
                    if file.is_file() and file.suffix.lower() in config.image_extensions:
                        cards.append(file)

            if cards:
                cards_by_category[category_settings.name] = cards

        return cards_by_category

    def get_bumazhki_cards(category: str = "all") -> list[Path]:
        """Возвращает плоский список картинок. Используется для статистики и проверок."""
        cards: list[Path] = []
        for category_cards in get_bumazhki_cards_by_category(category).values():
            cards.extend(category_cards)
        return cards

    def choose_balanced_bumazhki_cards(count: int) -> list[Path]:
        """
        Выбирает карты так, чтобы категории были равномерными.

        Сначала выбирается категория по кругу среди доступных категорий из конфига,
        и только потом случайная карта внутри неё. Поэтому категория с большим числом
        файлов не получает больший шанс выпадения.
        """
        cards_by_category = get_bumazhki_cards_by_category("all")

        if not cards_by_category:
            return []

        category_names = list(cards_by_category.keys())
        random.shuffle(category_names)

        decks_by_category: dict[str, list[Path]] = {}
        for category_name, cards in cards_by_category.items():
            deck = cards.copy()
            random.shuffle(deck)
            decks_by_category[category_name] = deck

        chosen_cards: list[Path] = []
        category_index = 0

        while len(chosen_cards) < count:
            category_name = category_names[category_index % len(category_names)]
            deck = decks_by_category[category_name]

            # Если карты этой категории закончились, перемешиваем её заново и допускаем повторы.
            if not deck:
                deck = cards_by_category[category_name].copy()
                random.shuffle(deck)
                decks_by_category[category_name] = deck

            chosen_cards.append(deck.pop())
            category_index += 1

        random.shuffle(chosen_cards)
        return chosen_cards

    def prepare_bumazhki_image(card_path: Path) -> Path:
        """
        Делает временную копию картинки в едином размере.
        Картинка не растягивается: она вписывается в рамку и центрируется.
        """
        config.cache_dir.mkdir(exist_ok=True)

        width, height = config.image_size
        cached_path = config.cache_dir / f"{card_path.stem}_{width}x{height}.png"

        # Если кэш свежее исходника — используем его.
        if cached_path.exists() and cached_path.stat().st_mtime >= card_path.stat().st_mtime:
            return cached_path

        img = Image.open(card_path).convert("RGBA")
        img.thumbnail(config.image_size, Image.Resampling.LANCZOS)

        canvas = Image.new(
            "RGBA",
            config.image_size,
            config.image_background + (255,),
        )

        x = (config.image_size[0] - img.width) // 2
        y = (config.image_size[1] - img.height) // 2

        canvas.alpha_composite(img, (x, y))
        canvas.convert("RGB").save(cached_path, "PNG", optimize=True)

        return cached_path

    def parse_mentioned_user_ids(mentions_text: str) -> list[int]:
        """
        Достаёт ID пользователей из строки slash-команды.

        Для /bumazhki не нужно доставать Member из cache.
        Достаточно ID, потому что Discord сам отрендерит <@id> как тег.
        """
        ids: list[int] = []
        seen: set[int] = set()

        for match in re.finditer(r"<@!?(\d+)>", mentions_text):
            user_id = int(match.group(1))

            if user_id not in seen:
                ids.append(user_id)
                seen.add(user_id)

        return ids

    @bot.tree.command(name="bumazhki", description="Раздать тегнутым людям случайные скрытые картинки")
    @app_commands.describe(
        players="Тегни людей через пробел, например: @Игрок1 @Игрок2",
    )
    async def bumazhki(
        interaction: discord.Interaction,
        players: str,
    ):
        try:
            await interaction.response.defer(thinking=True)
        except discord.NotFound:
            print("Discord interaction expired. Отправь /bumazhki заново.")
            return

        user_ids = parse_mentioned_user_ids(players)

        if not user_ids:
            await interaction.followup.send(
                "Не нашёл тегнутых людей. В поле `players` вставь именно упоминания через @.\n"
                "Пример: `/bumazhki players: @Игрок1 @Игрок2`",
                ephemeral=True,
            )
            return

        chosen_cards = choose_balanced_bumazhki_cards(len(user_ids))

        if not chosen_cards:
            category_list = ", ".join(config.category_names)
            await interaction.followup.send(
                f"Не нашёл картинки.\n"
                f"Проверь папку `{config.assets_dir}`.\n"
                f"Категории из `{config.config_path.name}`: {category_list}.",
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            f"🎲 Раздаю бумажки: {len(user_ids)} игрок(ов).",
            allowed_mentions=discord.AllowedMentions.none(),
        )

        mention_allowed = discord.AllowedMentions(users=True, roles=False, everyone=False)

        for user_id, card_path in zip(user_ids, chosen_cards):
            prepared_path = prepare_bumazhki_image(card_path)
            spoiler_name = f"SPOILER_{prepared_path.name}"
            file = discord.File(prepared_path, filename=spoiler_name, spoiler=True)

            await interaction.followup.send(
                content=f"<@{user_id}>",
                file=file,
                allowed_mentions=mention_allowed,
            )

    def get_bumazhki_show_files() -> list[Path]:
        """
        Возвращает готовые изображения для /bumazhki_show из папки assets_dir.
        Имена файлов берутся из show_image в разделах [category.*].
        """
        files = [config.assets_dir / name for name in config.show_image_names]
        return [file for file in files if file.exists()]

    @bot.tree.command(name="bumazhki_show", description="Показать возможные изображения")
    async def bumazhki_show(interaction: discord.Interaction):
        try:
            await interaction.response.defer(thinking=True)
        except discord.NotFound:
            print("Discord interaction expired. Отправь /bumazhki_show заново.")
            return

        files_to_send = get_bumazhki_show_files()

        if not files_to_send:
            expected_files = "`, `".join(config.show_image_names)
            await interaction.followup.send(
                "Не нашёл файлы для `/bumazhki_show`.\n"
                f"Ожидаются файлы в папке `{config.assets_dir}`:\n"
                f"`{expected_files}`",
                ephemeral=True,
            )
            return

        discord_files = [discord.File(path, filename=path.name) for path in files_to_send]

        missing = []
        for required_name in config.show_image_names:
            if not (config.assets_dir / required_name).exists():
                missing.append(required_name)

        lines = ["🧩 Готовые изображения для `/bumazhki_show`:"]
        for image_name in config.show_image_names:
            marker = "✅" if (config.assets_dir / image_name).exists() else "⚠️"
            lines.append(f"- {marker} {image_name}")

        if missing:
            lines.append("")
            lines.append("⚠️ Не найдены:")
            for name in missing:
                lines.append(f"- {name}")

        await interaction.followup.send(
            content="\n".join(lines),
            files=discord_files,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @bot.tree.command(name="bumazhki_info", description="Показать количество картинок для /bumazhki")
    async def bumazhki_info(interaction: discord.Interaction):
        category_counts = {
            category.name: len(get_bumazhki_cards(category.name))
            for category in config.categories
        }
        total = sum(category_counts.values())

        category_lines = [
            f"- {category}: `{count}`"
            for category, count in category_counts.items()
        ]

        category_order = "/".join(config.category_names)
        info_text = (
            "📦 Картинки для `/bumazhki` и `/bumazhki_show`:\n"
            + "\n".join(category_lines)
            + f"\n- total: `{total}`\n\n"
            f"В `/bumazhki` категории раздаются равномерно: {category_order} выбираются по кругу.\n"
            f"Настройки берутся из `{config.config_path.name}`.\n"
            "Команда `/bumazhki_show` отправляет готовые листы категорий, если они есть в `assets_dir`."
        )

        await interaction.response.send_message(
            info_text,
            ephemeral=True,
        )
