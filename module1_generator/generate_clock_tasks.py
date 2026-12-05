"""Generate deterministic analog-clock image tasks without business source data."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from module1_generator.generate_tasks import (  # noqa: E402
    TaskSpec,
    _format_question,
    _get_images_dir,
    _to_relative_posix,
    insert_tasks_idempotently,
)

SEED = 42
INK = "#172033"
MUTED = "#64748b"
BLUE = "#2563eb"
RED = "#dc2626"

EASY_TIMES = ["08:00", "02:30", "09:15", "04:45", "11:20", "01:35", "06:10", "10:50"]
MEDIUM_TIMES = ["03:05", "07:25", "10:40", "01:55", "05:10", "08:35", "12:20", "09:50"]
HARD_PAIRS = [
    ("08:10", "09:25"), ("10:35", "11:20"), ("01:50", "03:05"), ("04:15", "05:40"),
    ("06:55", "08:10"), ("09:20", "10:05"), ("02:25", "04:00"), ("07:40", "09:15"),
]


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _parse_time(value: str) -> tuple[int, int]:
    hour, minute = (int(part) for part in value.split(":"))
    return hour, minute


def _draw_clock(draw: ImageDraw.ImageDraw, center: tuple[int, int], radius: int,
                value: str, show_numerals: bool) -> None:
    cx, cy = center
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill="white", outline=INK, width=max(4, radius // 48))

    for minute in range(60):
        angle = math.radians(minute * 6 - 90)
        major = minute % 5 == 0
        inner = radius * (0.83 if major else 0.91)
        outer = radius * 0.96
        start = (cx + int(inner * math.cos(angle)), cy + int(inner * math.sin(angle)))
        end = (cx + int(outer * math.cos(angle)), cy + int(outer * math.sin(angle)))
        draw.line((start, end), fill=INK if major else MUTED,
                  width=max(2, radius // (32 if major else 62)))

    if show_numerals:
        numeral_font = _font(max(22, radius // 7))
        for hour in range(1, 13):
            angle = math.radians(hour * 30 - 90)
            distance = radius * 0.69
            x = cx + int(distance * math.cos(angle))
            y = cy + int(distance * math.sin(angle))
            draw.text((x, y), str(hour), fill=INK, font=numeral_font, anchor="mm")

    hour, minute = _parse_time(value)
    minute_angle = math.radians(minute * 6 - 90)
    hour_angle = math.radians(((hour % 12) + minute / 60) * 30 - 90)
    minute_end = (cx + int(radius * 0.70 * math.cos(minute_angle)),
                  cy + int(radius * 0.70 * math.sin(minute_angle)))
    hour_end = (cx + int(radius * 0.48 * math.cos(hour_angle)),
                cy + int(radius * 0.48 * math.sin(hour_angle)))
    draw.line((center, minute_end), fill=BLUE, width=max(5, radius // 24))
    draw.line((center, hour_end), fill=INK, width=max(7, radius // 18))
    pivot = max(10, radius // 14)
    draw.ellipse((cx - pivot, cy - pivot, cx + pivot, cy + pivot), fill=RED, outline="white", width=2)


def _render_clock_image(path: Path, times: list[str], labels: list[str], show_numerals: bool) -> None:
    if len(times) == 1:
        image = Image.new("RGB", (800, 800), "#f8fafc")
        draw = ImageDraw.Draw(image)
        _draw_clock(draw, (400, 400), 330, times[0], show_numerals)
    else:
        image = Image.new("RGB", (1120, 620), "#f8fafc")
        draw = ImageDraw.Draw(image)
        label_font = _font(34)
        centers = [(300, 355), (820, 355)]
        for center, time_value, label in zip(centers, times, labels):
            draw.text((center[0], 76), label, fill=INK, font=label_font, anchor="mm")
            _draw_clock(draw, center, 220, time_value, show_numerals)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=True)


def _clock_task(images: Path, name: str, difficulty: str, times: list[str], labels: list[str],
                question: str, answer: str, verifier: str, operation: str,
                show_numerals: bool) -> TaskSpec:
    image_file = images / f"clock_{name}.png"
    _render_clock_image(image_file, times, labels, show_numerals)
    return TaskSpec(
        domain="clock",
        chart_type="clock",
        difficulty=difficulty,
        image_path=_to_relative_posix(image_file),
        question=_format_question(question),
        ground_truth=answer,
        verifier_type=verifier,
        tolerance=0.0,
        metadata_json={
            "task_family": "analog_clock_reading",
            "seed": SEED,
            "operation": operation,
            "clock_times_12h": times,
            "clock_labels": labels,
            "show_numerals": show_numerals,
            "answer_unit": "minutes" if verifier == "numeric" else "12-hour time",
        },
    )


def build_clock_tasks(images: Path) -> list[TaskSpec]:
    """Build 24 reproducible clock tasks with answers derived from source times."""
    tasks: list[TaskSpec] = []
    for index, value in enumerate(EASY_TIMES, start=1):
        tasks.append(_clock_task(
            images, f"easy_{index:03d}", "easy", [value], ["Clock"],
            "Read the time shown on the clock. Give your answer in 12-hour HH:MM format.",
            value, "exact", "read_single_clock", True,
        ))

    for index, value in enumerate(MEDIUM_TIMES, start=1):
        tasks.append(_clock_task(
            images, f"medium_{index:03d}", "medium", [value], ["Clock"],
            "Read the time shown on the analog clock, using the minute ticks. Give your answer in 12-hour HH:MM format.",
            value, "exact", "read_single_clock_without_numerals", False,
        ))

    for index, (start, end) in enumerate(HARD_PAIRS, start=1):
        start_minutes = sum(value * multiplier for value, multiplier in zip(_parse_time(start), (60, 1)))
        end_minutes = sum(value * multiplier for value, multiplier in zip(_parse_time(end), (60, 1)))
        elapsed = end_minutes - start_minutes
        tasks.append(_clock_task(
            images, f"hard_{index:03d}", "hard", [start, end], ["Start", "End"],
            "The Start clock shows when an event began and the End clock shows when it finished. How many minutes elapsed? Answer with a number of minutes.",
            str(elapsed), "numeric", "elapsed_minutes_between_clocks", False,
        ))
    return tasks


def generate_clock_tasks() -> int:
    images = _get_images_dir()
    tasks = build_clock_tasks(images)
    inserted = insert_tasks_idempotently(tasks)
    print(f"[clock_tasks] Inserted {inserted}; {len(tasks) - inserted} already existed.")
    return inserted


if __name__ == "__main__":
    generate_clock_tasks()
