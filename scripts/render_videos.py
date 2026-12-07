#!/usr/bin/env python3
"""Render a distinct instructional MP4 video for each Office Class lesson.

Python: Pillow; system: FFmpeg with libx264.
Videos have no stage/scene labels or grade labels.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "prepared"
W, H, FPS = 1280, 720, 18
COLORS = {
    "dark": "#0E2E1D",
    "green": "#1B6B45",
    "mint": "#EAF3ED",
    "cream": "#FFF6E6",
    "gold": "#E09A2B",
    "ink": "#173426",
    "muted": "#52715C",
    "white": "#FFFFFF",
}


def font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            pass
    raise RuntimeError("Cyrillic font not found: install DejaVu Sans.")


F_20 = None
F_28 = None
F_33 = None
F_42 = None
F_52 = None


def init_fonts():
    global F_20, F_28, F_33, F_42, F_52
    F_20 = font(20)
    F_28 = font(28)
    F_33 = font(33, True)
    F_42 = font(42, True)
    F_52 = font(52, True)


STORIES = {
    7: [
        {
            "heading": "Выручка школьного буфета",
            "body": "В таблице есть цена и количество проданных товаров.",
            "formula": "Стоимость = Цена × Количество",
            "rows": [("Пирожок", "35", "18", "630"), ("Пирожок", "35", "7", "245"),
                     ("Булочка", "30", "12", "360"), ("Чай", "15", "30", "450")],
        },
        {
            "heading": "Перемножаем значения",
            "body": "Каждой цене соответствует количество в той же строке.",
            "formula": "35 × 18 = 630",
            "rows": [("Пирожок", "35", "18", "630"), ("Пирожок", "35", "7", "245"),
                     ("Булочка", "30", "12", "360"), ("Чай", "15", "30", "450")],
        },
        {
            "heading": "Складываем произведения",
            "body": "Получаем итог сразу для нескольких строк.",
            "formula": "630 + 245 + 360 + 450 = 1685",
            "rows": [("Пирожок", "35", "18", "630"), ("Пирожок", "35", "7", "245"),
                     ("Булочка", "30", "12", "360"), ("Чай", "15", "30", "450")],
        },
        {
            "heading": "Одна функция вместо двух действий",
            "body": "СУММПРОИЗВ перемножает пары значений и складывает результаты.",
            "formula": "=СУММПРОИЗВ(Цена;Колво)",
            "rows": [("Цена", "35", "30", "15"), ("Количество", "18", "12", "30"),
                     ("Итог", "630", "360", "450")],
        },
    ],
    8: [
        {
            "heading": "Найти оценку в журнале",
            "body": "Ученик и предмет выбираются независимо друг от друга.",
            "formula": "Ковалёв · Физика",
            "rows": [("Ученик", "Алгебра", "Физика", "История"),
                     ("Иванов", "4", "4", "5"), ("Ковалёв", "4", "5", "4"), ("Смирнова", "5", "4", "5")],
        },
        {
            "heading": "ПОИСКПОЗ находит строку",
            "body": "Для точного совпадения используется аргумент 0.",
            "formula": "=ПОИСКПОЗ(Ученик;Список;0)",
            "rows": [("Ученик", "Алгебра", "Физика", "История"),
                     ("Иванов", "4", "4", "5"), ("Ковалёв", "4", "5", "4"), ("Смирнова", "5", "4", "5")],
        },
        {
            "heading": "ПОИСКПОЗ находит столбец",
            "body": "Тот же приём определяет позицию выбранного предмета.",
            "formula": "=ПОИСКПОЗ(Предмет;Заголовки;0)",
            "rows": [("Ученик", "Алгебра", "Физика", "История"),
                     ("Иванов", "4", "4", "5"), ("Ковалёв", "4", "5", "4"), ("Смирнова", "5", "4", "5")],
        },
        {
            "heading": "ИНДЕКС возвращает значение",
            "body": "На пересечении нужной строки и столбца находится оценка.",
            "formula": "ИНДЕКС + ПОИСКПОЗ → 5",
            "rows": [("Ученик", "Алгебра", "Физика", "История"),
                     ("Иванов", "4", "4", "5"), ("Ковалёв", "4", "5", "4"), ("Смирнова", "5", "4", "5")],
        },
    ],
}



def register_lessons():
    """Load additional lesson scripts, keeping the original themed films 7 and 8."""
    for filename in ("video_stories_01_06.json", "video_stories_09_13.json"):
        entries = json.loads((ROOT / "scripts" / filename).read_text(encoding="utf-8"))
        for number, item in entries.items():
            STORIES[int(number)] = [
                {
                    "heading": step[0],
                    "body": step[1],
                    "formula": step[2],
                    "headers": item["headers"],
                    "rows": item["rows"],
                }
                for step in item["scenes"]
            ]


def fitted_font(draw, text, max_width, desired_size, bold=False):
    for size in range(desired_size, 16, -2):
        candidate = font(size, bold)
        if draw.textbbox((0, 0), text, font=candidate)[2] <= max_width:
            return candidate
    return font(17, bold)


def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def draw_frame(topic, scene_idx, local_t, total_t):
    scene = STORIES[topic][scene_idx]
    im = Image.new("RGB", (W, H), COLORS["dark"])
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((45, 37, 1235, 676), radius=27, fill=COLORS["white"])
    d.rounded_rectangle((45, 37, 1235, 120), radius=27, fill=COLORS["mint"])
    d.rectangle((45, 83, 1235, 120), fill=COLORS["mint"])
    d.text((82, 70), "ОФИСНЫЕ ТЕХНОЛОГИИ  /  LIBREOFFICE CALC", font=F_20, fill=COLORS["green"])
    d.text((82, 150), scene["heading"], font=fitted_font(d, scene["heading"], 1050, 42, True), fill=COLORS["ink"])
    d.text((82, 224), scene["body"], font=fitted_font(d, scene["body"], 1040, 23), fill=COLORS["muted"])
    d.rounded_rectangle((77, 272, 1200, 498), radius=15, fill=COLORS["mint"])
    d.rounded_rectangle((90, 286, 1187, 333), radius=9, fill=COLORS["green"])
    headers = scene.get("headers") or (("Наименование", "Цена", "Кол-во", "Сумма") if topic == 7 else ("Ученик", "Алгебра", "Физика", "История"))
    positions = [113, 530, 755, 965]
    for x, header in zip(positions, headers):
        d.text((x, 293), header, font=F_20, fill=COLORS["white"])
    rows = scene["rows"]
    for i, row in enumerate(rows):
        if i >= 4:
            break
        threshold = .08 + .13 * i
        reveal = ease((local_t - threshold) / .37)
        if reveal <= 0:
            continue
        x_shift = int(38 * (1 - reveal))
        y = 341 + i * 36
        if (topic == 7 and scene_idx == 1 and i == 0) or (topic == 8 and scene_idx == 3 and i == 2) or (topic not in (7, 8) and scene_idx == 3 and i == 0):
            d.rounded_rectangle((99, y-3, 1170, y+33), radius=5, fill=COLORS["cream"])
        for x, val in zip(positions, row):
            d.text((x + x_shift, y), val, font=F_20, fill=COLORS["ink"])
    d.rounded_rectangle((77, 525, 1200, 624), radius=15, fill=COLORS["cream"])
    if local_t > .25:
        fraction = ease((local_t-.25) / .65)
        d.text((104, 550), scene["formula"], font=fitted_font(d, scene["formula"], 1040, 33, True), fill=COLORS["green"])
        d.rounded_rectangle((105, 599, 105 + int(950 * fraction), 604), radius=2, fill=COLORS["gold"])
    # Subtle progress line; no "stage" or "scene" labels on screen.
    d.rounded_rectangle((77, 647, 1200, 653), radius=3, fill="#DCE8DF")
    d.rounded_rectangle((77, 647, 77 + max(3, int(1123 * total_t)), 653), radius=3, fill=COLORS["green"])
    return im


def render(topic, seconds_per_segment=5):
    out = OUT / f"video-{topic:02}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    total_frames = len(STORIES[topic]) * seconds_per_segment * FPS
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg not found")
    command = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
        "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264",
        "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(out)
    ]
    pipe = subprocess.Popen(command, stdin=subprocess.PIPE)
    assert pipe.stdin is not None
    try:
        for index in range(total_frames):
            scene_idx = min(len(STORIES[topic])-1, index // (seconds_per_segment*FPS))
            local_t = (index % (seconds_per_segment*FPS))/FPS
            img = draw_frame(topic, scene_idx, local_t, index/total_frames)
            pipe.stdin.write(img.tobytes())
        pipe.stdin.close()
        if pipe.wait() != 0:
            raise RuntimeError("FFmpeg failed")
    except Exception:
        if pipe.stdin and not pipe.stdin.closed:
            pipe.stdin.close()
        pipe.kill()
        pipe.wait()
        raise
    print(f"Rendered: {out} ({out.stat().st_size/1024/1024:.1f} MiB)")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    register_lessons()
    parser.add_argument("--lesson", type=int, choices=sorted(STORIES))
    args = parser.parse_args()
    init_fonts()
    for number in [args.lesson] if args.lesson else sorted(STORIES):
        render(number)
