"""Join all 17 annotated MP4 chapters without recompression. Require matching profiles."""

import json
import subprocess
import tempfile
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "docs/videos"
CHAPTERS = [
    (
        "Інспекція обладнання",
        "Пошук невідомих міток, видимість, радіус 2 м, сканування, звіти й повернення.",
    ),
    (
        "Два ретранслятори",
        "R1 і R2, приріст покриття за прогнозом, вибір ланки та чотири методи.",
    ),
    (
        "Динамічний цех",
        "Ворота, навантажувач, переміщення контейнера, затухання й порівняння зі статичною сценою.",
    ),
    (
        "Канал і карта оператора",
        "Остання отримана позиція та карта, накопичення черги, відеопакети й прострочений звіт.",
    ),
    (
        "Енергетичний резерв",
        "Дві спроби з однаковими 9 Вт·год, пізнє та завчасне повернення, таблиця результатів.",
    ),
    (
        "Конструктор і Sionna RT",
        "П’ять пресетів, геометрія, матеріали, копіювання, Tx/Rx, JSON, вимір, вертикальна сітка та ZIP.",
    ),
    (
        "Відновлення зв’язку у Gazebo",
        "Запуск GPR, телеметрія під час руху, радіотінь, відновлення і зупинка.",
    ),
    (
        "Ручне керування у Gazebo",
        "Монтаж Rx, керування, гальмування, запис показів і завершення симуляції.",
    ),
    (
        "Оцінювання моделей",
        "Обсяг вибірки, GPR та IDW, невизначеність, контрольна вибірка, невдалі спроби й CSV.",
    ),
    (
        "Архіви та параметри серій",
        "Невдача GPR, часовий зріз, карта висот, еталон, шари, експорт ZIP, вибір світу, paired і full.",
    ),
    (
        "Запуск серії",
        "Контрольний епізод B1 з одним воркером, хід обчислень, результат та завантаження архіву.",
    ),
    (
        "Сітковий програвач JSONL",
        "Три записи warehouse-b. Маршрут, графік сигналу та стан алгоритму на вибраному кроці.",
    ),
    (
        "Розширені місії Gazebo",
        "Активний збір даних, переміщення Tx, стаціонарний вузол, перевищення бюджету та кілька цілей.",
    ),
    (
        "SLAM Toolbox і Nav2",
        "Відтворення журналу Gazebo у цеху №41. Відкриття карти, цілі Nav2 та RSSI.",
    ),
    (
        "Пульт на стенді ROS 2",
        "Вісім фаз тесту з імітацією Joy, тайм-аутом і повторним дозволом. Без електроприводів.",
    ),
    (
        "Дослідження невідомого простору",
        "П’ять стратегій, часткова карта, прогноз і невизначеність, еталон і ліміти 5–30 с.",
    ),
    (
        "Рухомий екран та режими RC",
        "Три частоти, 13 положень металевого екрана, 3D і 2D поля, запас сигналу й бюджет каналу.",
    ),
]


def inspect(path):
    result = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)]
        )
    )
    v = result["streams"][0]
    if (v["codec_name"], v["width"], v["height"], v["r_frame_rate"], v["pix_fmt"]) != (
        "h264",
        1920,
        1080,
        "24/1",
        "yuv420p",
    ):
        raise ValueError(path)
    return int(v["nb_frames"])


def stamp(frames):
    m, s = divmod(frames // 24, 60)
    return f"{m:02}:{s:02}"


def main():
    files = sorted(DIR.glob("[0-9][0-9]-*.mp4"))
    if len(files) != len(CHAPTERS):
        raise ValueError("Missing footage")
    total = 0
    meta = [";FFMETADATA1"]
    table = []
    for i, (path, (name, description)) in enumerate(zip(files, CHAPTERS), 1):
        if not path.name.startswith(f"{i:02}-"):
            raise ValueError(path)
        n = inspect(path)
        meta += [
            "[CHAPTER]",
            "TIMEBASE=1/24",
            f"START={total}",
            f"END={total + n}",
            f"title={i:02} · {name}",
        ]
        table.append(
            f"| {stamp(total)} | [{i:02} · {name}]({path.name}) | {n / 24:.1f} с | {description} |"
        )
        total += n
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "list.txt"
        tags = Path(temp) / "chapters.txt"
        source.write_text("".join(f"file '{p}'\n" for p in files))
        tags.write_text("\n".join(meta) + "\n")
        target = DIR / "radio-lab.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(source),
                "-i",
                str(tags),
                "-map",
                "0:v",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(target),
            ],
            check=True,
        )
        if inspect(target) != total:
            raise RuntimeError("Frame count changed")
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-threads",
                "2",
                "-i",
                str(target),
                "-f",
                "null",
                "-",
            ],
            check=True,
        )
    (DIR / "README.md").write_text(
        f"""# Відеотека Radio Lab

**[Повний відеопосібник · {stamp(total)}](radio-lab.mp4)** · [Загальний посібник](../RADIO_LAB.md) · [Інспекція](../INSPECTION.md)

Відео записано у Full HD 1920 × 1080, H.264, 24 кадри/с. У файлі є 17 розділів з українськими назвами. Відкрийте MP4 у програвачі з підтримкою розділів або оберіть окреме відео нижче. На GitHub великі файли можна завантажити через **Download raw file**. Записи прискорені, з паузами й текстовими поясненнями, без звукової доріжки. Годинник місії показує час симуляції.

| Початок | Окреме відео | Довжина | Що показано |
|---|---|---:|---|
"""
        + "\n".join(table)
        + """

## Джерела кадрів

- Розділи 01–05 і 16 відтворюють результати сіткових симуляцій у Radio Lab. [48 інспекцій](../../research/inspection/results.csv) і [120 досліджень цеху](../../research/exploration/limits.csv) мають різні завдання.
- Розділи 06–11 записані через браузер із запущеним сервісом Radio Lab. Для 06, 07, 08 та 11 збережено [ZIP і дані перевірки](../../research/showcase/full-hd/README.md). Розділи 09 і 10 також використовують готові дослідницькі архіви.
- Розділи 12 і 13 показують [пілотні записи](../../research/grid-pilot/train/) та архіви [coverage-3d](../../research/coverage-3d/) і [advanced-3d](../../research/advanced-3d/).
- Розділ 14 побудовано за [часовою шкалою SLAM](../../research/exploration/gazebo-vantage-41.jsonl). Розділ 15 показує фактичну останню команду кожної фази [локального тесту ROS](../../research/inspection/bench.json). Пульта та фізичного Husky до стенда не підключали.

- Розділ 17 показує [окремий дослід](../RC.md) у Sionna RT з нерухомим приймачем і металевим екраном. Для частот нижче 1 ГГц використано наближення властивостей матеріалів.

## Як перезаписати

Команди нижче перезаписують відповідні MP4. Запускайте їх у власній копії репозиторію. Для епізодів із рухом потрібен ізольований симулятор. Перед записом підготуйте сторінки, як описано в [посібнику](../RADIO_LAB.md), й імпортуйте архіви для розділу 13. Потрібні Python Playwright, Chromium, FFmpeg з libx264, ffprobe та matplotlib.

```bash
python scripts/load_example_runs.py --source research/coverage-3d/20261212T150108Z-6e48cd12.zip
for folder in hard-layout1-explore-heading hard-layout1-direct-dynamic-relay hard-layout1-strict-budget hard-layout2-traverse-learned
do
    python scripts/load_example_runs.py --source "research/advanced-3d/$folder"
done
python scripts/film_lab.py inspection
python scripts/film_lab.py editor live
# Зупиніть симуляцію попередньої місії перед новим ручним запуском.
python scripts/film_lab.py manual research recordings campaign
python scripts/film_lab.py grid advanced exploration screen
python scripts/film_telemetry.py
python scripts/assemble_tour.py
```

Параметр `--url` задає адресу Radio Lab, `--chromium` — шлях до браузера. Запис епізоду з Gazebo залежить від швидкості симуляції. Тривалості після перезапису можуть змінитися. Остання команда перевіряє параметри MP4, об’єднує відео, додає розділи, перевіряє число кадрів, декодує результат і оновлює таблицю.
"""
    )
    print(total, stamp(total))


if __name__ == "__main__":
    main()
