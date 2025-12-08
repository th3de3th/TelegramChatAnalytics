#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import json
import argparse
from collections import defaultdict
from datetime import datetime
from pathlib import Path
import pandas as pd
import re


def parse_date(dstr):
    """Парсер ISO-даты из Telegram JSON."""
    if not dstr:
        return None
    dstr = dstr.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(dstr)
    except Exception:
        return None


def extract_text(msg):
    """
    Извлекает текст сообщения:
    - если text == "строка" -> возвращаем как есть
    - если text == [строки и объекты] -> склеиваем текстовые части
    """
    t = msg.get("text")
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        parts = []
        for el in t:
            if isinstance(el, str):
                parts.append(el)
            elif isinstance(el, dict):
                txt = el.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
        return "".join(parts)
    return ""


def tokenize(text):
    """Грубый токенайзер: делим по не-буквам/цифрам, оставляем рус/латиницу и цифры."""
    cleaned = re.sub(r"[^0-9A-Za-zА-Яа-яЁё]+", " ", text)
    tokens = [t.lower() for t in cleaned.split() if t.strip()]
    return tokens


def ensure_user(stats, uid, name=None):
    """Создаём/обновляем запись пользователя в stats по user_id."""
    if uid is None:
        return
    if uid not in stats:
        stats[uid] = {
            "user_id": uid,
            "user": name or "",
            "total_records": 0,
            "total_messages": 0,
            "photo_messages": 0,
            "sticker_messages": 0,
            "first_date": None,
            "last_date": None,
            "media_counts": defaultdict(int),
            "total_chars": 0,
            "total_words": 0,
            "join_date": None,    # дата вступления по link
            "invite_date": None,  # дата приглашения через invite_members
        }
    else:
        if not stats[uid]["user"] and name:
            stats[uid]["user"] = name


def process_chat(input_path):
    """Основная логика подсчёта статистики по JSON-экспорту Telegram."""
    with input_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    messages = data.get("messages", [])
    stats = {}

    for msg in messages:
        mtype = msg.get("type")
        dt = parse_date(msg.get("date"))

        # Базовый user_id / имя для message и части service
        uid = None
        name = None

        if msg.get("from_id") is not None:
            uid = msg.get("from_id")
            name = msg.get("from") or ""
        elif msg.get("actor_id") is not None:
            uid = msg.get("actor_id")
            name = msg.get("actor") or ""

        # Для почти всех случаев это "владелец" записи (сообщения/сервиса)
        if uid is not None:
            ensure_user(stats, uid, name)
            u = stats[uid]
            # Любая запись (message/service) увеличивает total_records
            u["total_records"] += 1

            # Общий диапазон активностей (по всем типам)
            if dt:
                if u["first_date"] is None or dt < u["first_date"]:
                    u["first_date"] = dt
                if u["last_date"] is None or dt > u["last_date"]:
                    u["last_date"] = dt

        # ---- Обычные сообщения ----
        if mtype == "message":
            if uid is None:
                # сообщение без from_id – пропускаем
                continue

            u = stats[uid]
            u["total_messages"] += 1

            # Текст: считаем символы и слова
            text = extract_text(msg).strip()
            if text:
                u["total_chars"] += len(text)
                tokens = tokenize(text)
                u["total_words"] += len(tokens)

            # Фото
            if msg.get("photo") is not None:
                u["photo_messages"] += 1

            # Медиа-типы
            media_type = msg.get("media_type")
            if media_type:
                u["media_counts"][media_type] += 1
                if media_type == "sticker":
                    u["sticker_messages"] += 1

            # Файлы без media_type
            if msg.get("file") is not None and not media_type:
                u["media_counts"]["file"] += 1

        # ---- Сервисные сообщения ----
        elif mtype == "service":
            action = msg.get("action")

            # 1) Вступление по ссылке
            if action == "join_group_by_link":
                # пользователь – actor_id или from_id
                uid2 = msg.get("actor_id") or msg.get("from_id")
                name2 = msg.get("actor") or msg.get("from") or ""
                if uid2 is not None:
                    ensure_user(stats, uid2, name2)
                    u2 = stats[uid2]
                    if dt:
                        if u2["join_date"] is None or dt < u2["join_date"]:
                            u2["join_date"] = dt

            # 2) Приглашение участников
            elif action == "invite_members":
                members = msg.get("members") or []
                if not isinstance(members, list):
                    members = [members]

                for member_name in members:
                    if not member_name:
                        continue

                    # Ищем пользователя по имени (точное совпадение строки)
                    for u2 in stats.values():
                        if u2["user"] == member_name:
                            if dt:
                                if u2["invite_date"] is None or dt < u2["invite_date"]:
                                    u2["invite_date"] = dt
                            break

    # Собираем множество всех media_types
    all_media_types = set()
    for u in stats.values():
        all_media_types.update(u["media_counts"].keys())
    all_media_types = sorted(all_media_types)

    # Формируем итоговые строки
    rows = []
    for u in stats.values():
        total_msg = u["total_messages"] or 1  # чтобы не делить на ноль

        row = {
            "user": u["user"],
            "user_id": u["user_id"],
            "total_records": u["total_records"],
            "total_messages": u["total_messages"],
            "photo_messages": u["photo_messages"],
            "sticker_messages": u["sticker_messages"],
            "avg_chars_per_message": float(u["total_chars"]) / float(total_msg),
            "avg_words_per_message": float(u["total_words"]) / float(total_msg),
            "first_date": u["first_date"].isoformat(sep=" ") if u["first_date"] else None,
            "last_date": u["last_date"].isoformat(sep=" ") if u["last_date"] else None,
            "join_date": u["join_date"].isoformat(sep=" ") if u["join_date"] else None,
            "invite_date": u["invite_date"].isoformat(sep=" ") if u["invite_date"] else None,
        }

        # Колонки по каждому типу вложений
        for mt in all_media_types:
            row["media_" + mt] = u["media_counts"].get(mt, 0)

        rows.append(row)

    df = pd.DataFrame(rows)

    # Сортировка: по количеству сообщений, затем по количеству записей
    df_sorted = df.sort_values(
        by=["total_messages", "total_records"], ascending=False
    )

    return df_sorted


def main():
    parser = argparse.ArgumentParser(
        description="Аналитика по Telegram JSON экспорту чата"
    )
    parser.add_argument("input", help="Путь к JSON-файлу экспорта чата")
    parser.add_argument(
        "-o",
        "--output",
        default="chat_users_stats.csv",
        help="Путь для сохранения CSV (по умолчанию: chat_users_stats.csv)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=30,
        help="Сколько пользователей показать в консоли (по умолчанию: 30)",
    )

    args = parser.parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)

    df_sorted = process_chat(input_path)

    # Сохраняем полный CSV
    df_sorted.to_csv(output_path, index=False, encoding="utf-8-sig")
    print("CSV со статистикой сохранён в: {}".format(output_path))

    # Печатаем топ-N в консоль
    print("\nТоп пользователей по количеству сообщений:\n")
    print(df_sorted.head(args.top).to_string(index=False))


if __name__ == "__main__":
    main()

