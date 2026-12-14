"""Capture real Radio Lab interfaces using local Chromium and ffmpeg, one chapter per MP4."""

import argparse
from pathlib import Path

from film_encode import Recording
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/videos"


class Film:
    def __init__(self, page, base):
        self.p = page
        self.base = base
        self.proc = None
        self.errors = []
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.set_default_timeout(45000)

    def open(self, name, url, title):
        self.close()
        print(name, flush=True)
        self.p.goto("about:blank")
        self.p.goto(self.base + url)
        self.p.wait_for_timeout(1300)
        self.p.evaluate(
            """title=>{
            const footer=document.createElement('div');
            footer.id='film-caption';
            footer.style.cssText='position:fixed;z-index:99999;background:#1c4335;color:#fff;left:0;right:0;bottom:0;height:68px;display:flex;align-items:center;padding:0 28px;font:550 21px system-ui;pointer-events:none';
            const b=document.createElement('b');b.style.cssText='color:#d1eab3;margin-right:25px;font-size:16px;letter-spacing:1px;white-space:nowrap';b.textContent=title;
            footer.append(b,document.createElement('span'));document.body.append(footer);
        }""",
            title,
        )
        self.p.add_style_tag(
            content=".lab-layout,.layout{height:calc(100vh - 137px)!important}body{padding-bottom:68px}.lab-layout .viewer{min-height:380px}.experiment-status{padding-block:8px!important}.experiment-status canvas{height:69px!important}"
        )
        self.proc = Recording(OUT / (name + ".mp4"))

    def shot(self, text=None, frames=22, delay=160):
        if text is not None:
            self.p.locator("#film-caption span").evaluate(
                "(el,t)=>el.textContent=t", text
            )
        self.p.wait_for_timeout(delay)
        self.proc.write(self.p.screenshot(type="png"), frames)

    def close(self):
        if self.proc:
            self.proc.close()
            self.proc = None
            if self.errors:
                raise RuntimeError(self.errors)

    def live(self):
        p = self.p
        self.open(
            "07-live",
            "/experiments.html?method=GPR-pathloss&beta=1",
            "GAZEBO  /  НАЖИВО",
        )
        p.select_option("#mission-select", "shadow")
        p.select_option("#response-profile", "benchmark")
        self.shot(
            "Місія за перешкодою. Вибираємо GPR для оцінки сигналу й автоматичного повернення.",
            30,
        )
        p.click("#start-mission")
        self.shot("Запускаються Gazebo та Nav2. Передавач залишається на базі.", 22)
        p.wait_for_function(
            """()=>{const s=window.experimentLab?.getState();return s?.mission?.status==='running'&&s?.experiment?.status==='running'&&s.experiment.experiment_id===s.mission.experiment_id}""",
            timeout=190000,
        )
        last = None
        for i in range(350):
            status = p.evaluate(
                """()=>{let s=window.experimentLab?.getState();return [s?.experiment?.status,document.querySelector('#mode').textContent,document.querySelector('#rssi').textContent]}"""
            )
            if status != last:
                print(status, flush=True)
            if status[0] in (
                "RECOVERED_WAIT",
                "FAILED",
                "CANCELLED",
                "MISSION_COMPLETE",
            ):
                self.shot("Підсумок місії та останній отриманий показ RSSI.", 32)
                p.click("#robot-close")
                self.shot("Положення шасі й антени приймача після завершення руху.", 23)
                break
            if not last or status[2] != last[2]:
                self.shot(
                    "Телеметрія симулятора у прискореному відтворенні. Графік оновлюється з кожним виміром.",
                    3,
                    40,
                )
            last = status
            p.wait_for_timeout(680)
        else:
            raise RuntimeError("Mission timeout")

    def screen(self):
        p = self.p
        self.open(
            "17-screen", "/experiments.html?mode=screen", "17  /  ДИНАМІКА RSSI ТА RC"
        )
        p.wait_for_selector("#sweep")
        p.click("#reference")
        self.shot(
            "Нерухомі Tx і Husky. Без металевого екрана приймач отримує −42,3 dBm на частоті 2,4 ГГц.",
            48,
        )
        for i in range(13):
            self.step(
                i,
                "Рухаємо лише екран. Для кожного положення Sionna RT розрахувала 644 точки поля.",
                7,
                "#sweep",
            )
        p.click("#weakest")
        self.shot(
            "При Y = −3 м маємо −80,0 dBm. Тут прийнята потужність зменшилася на 37,8 dB.",
            46,
        )
        p.select_option("#field-type", "reference")
        p.click("#top")
        self.shot(
            "Вигляд зверху. У різних точках сигнал може слабшати або посилюватися через відбиття.",
            40,
        )
        p.select_option("#field-type", "reference-height")
        p.click("#fit")
        for value, message in [
            (
                "868",
                "На 868 МГц змінюється довжина хвилі. Для матеріалів узято сталі коефіцієнти з 1 ГГц.",
            ),
            ("915", "915 МГц теж є наближенням. Усі три поля обчислено окремо."),
            (
                "2400",
                "Повертаємося до 2,4 ГГц. Обираємо швидкість каналу й частоту команд.",
            ),
        ]:
            p.select_option("#band", value)
            self.shot(message, 37)
        for value, message in [
            (
                "0",
                "У режимі 9,6 кбіт/с достатньо місця для коротких команд і телеметрії. Карта відстає.",
            ),
            (
                "1",
                "При 57,6 кбіт/с поміщається карта 8 КіБ за 5 секунд. На великий звіт потрібно понад 3 хвилини.",
            ),
            (
                "2",
                "Навіть 250 кбіт/с замало для відео 1 Мбіт/с. Командний канал плануємо окремо.",
            ),
        ]:
            p.select_option("#rate", value)
            self.shot(message, 44)
        p.select_option("#power", "0")
        self.shot("Зменшуємо потужність. Запас у тіні падає нижче заданого порога.", 36)
        p.click("#reference")
        self.shot(
            "Прибираємо екран. За тієї самої потужності запас знову достатній. Це розрахунок для моделі.",
            45,
        )

    def editor(self):
        p = self.p
        self.open("06-builder", "/", "КОНСТРУКТОР  /  SIONNA RT")
        p.wait_for_function("window.radioLab?.getRobotMeshCount()===6")
        for preset, title in [
            ("empty", "Починаємо з порожньої сцени."),
            ("corridor", "Коридор допомагає перевірити рух у вузькому просторі."),
            ("warehouse", "Склад зі стелажами."),
            ("courtyard", "Подвір’я з кількома будівлями."),
            ("room", "Для вимірювань вибираємо кімнату."),
        ]:
            p.click('[data-preset="' + preset + '"]')
            self.shot(title, 16, 350)
        for key, text in [
            ("add-wall", "Окремі сегменти стіни мають власні розміри та координати."),
            ("add-door", "Дверна стіна складається з трьох частин із прорізом."),
            ("add-roof", "Перемикаємо прозорість стелі й стін."),
            ("xray", "Переглядаємо внутрішню геометрію."),
            ("add-block", "Додаємо перешкоду та вибираємо матеріал."),
        ]:
            p.click("#" + key)
            self.shot(text)
        p.select_option("#material", "metal")
        p.fill("[data-property=yaw_rad]", "35")
        p.dispatch_event("[data-property=yaw_rad]", "change")
        p.click("#rotate")
        self.shot(
            "Зміна кута й матеріалу перешкоди. Товщина шару впливає на радіомодель."
        )
        p.click("#duplicate")
        p.click("#translate")
        p.click("#top")
        self.shot("Копіюємо об’єкт, вмикаємо переміщення та огляд зверху.")
        p.click("#delete")
        p.click("#fit")
        p.click("[data-preset=room]")
        p.click("#tree [data-select=tx]")
        self.shot("У дереві сцени вибираємо Tx для перевірки розміщення передавача.")
        p.click("#tree [data-select=rx]")
        z = p.locator('#inspector [data-property=position][data-index="2"]')
        z.fill("1.8")
        z.dispatch_event("change")
        self.shot("Піднімаємо приймач на 1,8 м та застосовуємо зміни.")
        with p.expect_download() as downloaded:
            p.click("#save")
        p.set_input_files("#file", downloaded.value.path())
        p.wait_for_timeout(570)
        self.shot("Експортуємо сцену в JSON і знову завантажуємо її.")
        p.click("#apply")
        p.wait_for_selector("#dirty", state="hidden", timeout=95000)
        p.click("#measure")
        p.wait_for_function(
            "window.radioLab?.getState()?.measurement?.position_m?.[2]===1.8",
            timeout=60000,
        )
        self.shot("Sionna RT повертає потужність, SNR і кількість радіошляхів.", 32)
        for k, v in dict(
            gx0=-1, gx1=1, gy0=0, gy1=0, gz0=1, gz1=2, gsx=1, gsy=1, gsz=1
        ).items():
            p.fill("#" + k, str(v))
        self.shot(
            "Сітка з трьома позиціями по X та двома висотами. Усього шість вимірювань."
        )
        with p.expect_response(lambda r: r.url.endswith("/api/grid/start")) as response:
            p.click("#grid")
        assert response.value.ok
        p.wait_for_function(
            "window.radioLab?.getState()?.job?.status==='completed'", timeout=70000
        )
        identity = response.value.json()["dataset_id"]
        link = p.locator('#datasets a[href="/api/datasets/' + identity + '.zip"]')
        link.scroll_into_view_if_needed()
        with p.expect_download() as downloaded:
            link.click()
        self.shot("ZIP із CSV, JSONL, маніфестом і геометрією готовий до аналізу.", 35)
        print(downloaded.value.suggested_filename, flush=True)

    def manual(self):
        p = self.p
        self.open("08-manual", "/", "GAZEBO  /  КЕРУВАННЯ")
        p.wait_for_function("window.radioLab?.getRobotMeshCount()===6")
        p.click("[data-preset=room]")
        p.click("#tree [data-select=rx]")
        p.select_option("#rx-mode", "husky")
        self.shot(
            "Кріпимо приймач на модель Husky. Система координат антени рухається разом із роботом.",
            30,
        )
        p.click("#apply")
        p.wait_for_selector("#dirty", state="hidden", timeout=75000)
        p.click("#run")
        self.shot("Запускаємо Gazebo та чекаємо на перші покази телеметрії.")
        p.wait_for_function(
            "window.radioLab?.getState()?.robot_status==='running'", timeout=120000
        )
        p.click("#record")
        p.wait_for_function("!!window.radioLab?.getState()?.recording")
        self.shot("Починаємо запис вимірювань у симуляторі.", 24)
        for key, text in [
            ("forward", "Рух прямо під час утримання кнопки."),
            ("left", "Розворот зі зміною орієнтації антени."),
            ("forward", "Нові позиції поповнюють набір даних."),
        ]:
            loc = p.locator("[data-drive=" + key + "]")
            loc.hover()
            p.mouse.down()
            try:
                for _ in range(5):
                    self.shot(text, 5, 310)
            finally:
                p.mouse.up()
            p.click("#brake")
        p.click("#record")
        self.shot("Зупиняємо запис. Набір доступний для експорту.", 30)
        p.click("#stop")
        self.shot("Завершення симуляції Husky.", 20, 1400)

    def research(self):
        p = self.p
        self.open("09-research", "/research.html", "ПЕРЕВІРКА МОДЕЛЕЙ")
        p.wait_for_function("window.researchLab?.field()==='district-a'")
        self.shot(
            "Порівнюємо прогноз за вимірами навчальної частини з незалежним еталоном.",
            30,
        )
        p.locator("#learning").evaluate("e=>e.scrollIntoView({block:'start'})")
        for i in range(15):
            p.locator("#prefix").evaluate(
                "(e,v)=>{e.value=+e.max*v/14;e.dispatchEvent(new Event('input'))}", i
            )
            self.shot(
                "Збільшуємо навчальну вибірку. Контрольні точки залишаються тими самими.",
                4,
                80,
            )
        p.select_option("#profile", "gpr-tuned")
        p.select_option("#map-layer", "std")
        self.shot("У моделі GPR перемикаємо карту на локальну невизначеність.", 30)
        p.select_option("#profile", "idw")
        p.select_option("#field", "warehouse-b")
        p.select_option("#map-layer", "mean")
        self.shot(
            "IDW на іншому полі. Модель використовує відстані до виміряних точок.", 30
        )
        for sel, text in [
            ("holdout", "Окрема оцінка помилок на відкладених даних."),
            ("cohort-cards", "Успішність різних серій на основі збережених журналів."),
            ("trial-table", "Окремі проїзди та посилання на їхні записи."),
            ("repeat", "Повторні спроби та обмеження оцінювання."),
            ("local", "Локальні експерименти з поточного середовища."),
        ]:
            if sel == "trial-table":
                p.select_option("#outcome-filter", "failed")
                text = "Фільтр показує невдалі спроби, включно з відхиленнями маршруту."
            p.locator("#" + sel).evaluate("e=>e.scrollIntoView({block:'center'})")
            self.shot(text, 27, 420)
        with p.expect_download() as dl:
            p.locator('a[href="/api/research/files/map-scores.csv"]').first.click()
        self.shot(
            "Експортуємо метрики карт як " + dl.value.suggested_filename + ".", 26
        )

    def recordings(self):
        p = self.p
        overview = p.request.get(self.base + "/api/research").json()
        e = overview["examples"]["gpr_failure"]
        self.open(
            "10-replay",
            f"/experiments.html?evidence={e['cohort']}&run={e['experiment_id']}&layer=height&phase=decision",
            "ЗАПИСИ  /  АНАЛІЗ",
        )
        p.wait_for_function("!!window.experimentLab?.getReplay()")
        self.shot("Розбираємо збережений невдалий проїзд без запуску нової місії.", 26)
        for opt in ["5", "16"]:
            p.select_option("#surface-scale", opt)
            self.shot(
                "Масштаб рельєфу змінює лише відображення, значення RSSI залишаються незмінними."
            )
        p.select_option("#surface-sensitivity", "20")
        self.shot(
            "Підвищена чутливість допомагає побачити невеликі перепади потужності."
        )
        p.select_option("#reference-select", "evidence")
        self.shot(
            "Після завершення місії можна відкрити еталонне поле для зіставлення.",
            30,
            500,
        )
        for layer, title in [
            ("observations", "Фактичні виміри вздовж маршруту."),
            ("mean", "Середній прогноз потужності."),
            ("std", "Невизначеність моделі."),
            ("lower", "Нижня оцінка для консервативного планування."),
            ("height", "Сигнал у вигляді тривимірної поверхні."),
        ]:
            p.select_option("#layer", layer)
            self.shot(title, 17)
        for i in range(21):
            p.locator("#timeline").evaluate(
                "(el,i)=>{el.value=+el.min+(el.max-el.min)*i/20;el.dispatchEvent(new Event('input'))}",
                i,
            )
            self.shot(
                "Перемотуємо до моменту рішення. На карті з’являються лише вже зібрані виміри.",
                4,
                90,
            )
        with p.expect_download():
            p.locator("#selected-record a[download]").click()
        self.shot("Завантажуємо ZIP з конфігурацією, часовою шкалою і метриками.", 25)
        p.click("[data-tab=live]")
        for sel in [
            "shadow",
            "office",
            "warehouse",
            "district",
            "courtyard",
            "current",
        ]:
            if not p.locator(f"#mission-select option[value={sel}]").count():
                continue
            p.select_option("#mission-select", sel)
            self.shot(
                "Переглядаємо доступні світи й режим запуску поточної сцени конструктора.",
                12,
                400,
            )
        p.click("[data-tab=batch]")
        p.fill("#runs", "20")
        p.select_option("#workers", "2")
        p.select_option("#batch-method", "all")
        p.select_option("#batch-protocol", "paired")
        self.shot(
            "Налаштування парної серії. Вибираємо кількість випробувань, воркерів і методи.",
            33,
        )
        p.select_option("#batch-method", "GPR-pathloss")
        p.select_option("#batch-protocol", "full")
        p.locator("#resume-id").scroll_into_view_if_needed()
        self.shot(
            "Панель повного протоколу та продовження серії за її ідентифікатором.", 26
        )

    def campaign(self):
        p = self.p
        self.open("11-campaign", "/experiments.html", "СЕРІЯ  /  GAZEBO")
        p.click("[data-tab=batch]")
        p.select_option("#batch-method", "B1")
        p.fill("#runs", "1")
        p.select_option("#workers", "1")
        p.select_option("#batch-protocol", "full")
        self.shot(
            "Контрольний епізод B1. Один воркер проходить повний маршрут із початкової позиції.",
            32,
        )
        with p.expect_response(lambda r: r.url.endswith("/api/campaign/start")) as task:
            p.click("#start-batch")
        print(task.value.status, task.value.text()[:180], flush=True)
        assert task.value.ok
        self.shot(
            "Серія отримує ідентифікатор. Результати кожної спроби записуються на диск.",
            24,
        )
        watching = False
        for i in range(230):
            s = p.request.get(self.base + "/api/campaign/state").json()
            if not i % 10:
                print(
                    s["status"],
                    s.get("completed"),
                    str(s.get("error"))[:90],
                    flush=True,
                )
            if s["status"] not in ("starting", "running", "finishing"):
                break
            if not watching and s["status"] == "running" and i >= 8:
                p.select_option("#watch-worker", "0")
                watching = True
            if i % 2 == 0:
                self.shot(
                    "Карта воркера оновлюється за вимірами місії. Висота показує прогноз RSSI.",
                    4,
                    80,
                )
            p.wait_for_timeout(1600)
        p.select_option("#watch-worker", "")
        p.wait_for_timeout(1600)
        print(str(s.get("quality"))[:320], flush=True)
        self.shot(
            "Завершено. Перевіряємо кількість успішних та невдалих спроб у звіті.", 35
        )
        if p.locator("#batch-download").is_visible():
            with p.expect_download() as archive:
                p.click("#batch-download")
            print(archive.value.suggested_filename, flush=True)
            self.shot("Завантажуємо архів серії для повторного аналізу.", 24)

    def step(self, t, caption=None, n=3, scrub="#scrub"):
        self.p.locator(scrub).evaluate(
            "(s,v)=>{s.value=v;s.dispatchEvent(new Event('input'))}", str(t)
        )
        self.shot(caption, n, 60)

    def tab(self, name):
        self.p.click("[data-mode=" + name + "]")

    def inspection(self):
        p = self.p
        self.open("01-inspection", "/inspection.html", "01  /  ІНСПЕКЦІЯ")
        p.wait_for_selector("#facts b")
        p.click("#zero")
        p.uncheck("#walls")
        self.shot(
            "Старт із частковою картою. Husky шукає 10 невідомих міток обладнання.", 32
        )
        for t in range(1, 9):
            self.step(t, n=5)
        p.click("#close")
        self.step(9, "Робот зупиняється в межах двох метрів від мітки №2.", 22)
        for t in [10, 11, 12, 13, 14, 15]:
            self.step(
                t,
                "П’ять секунд нерухомого огляду. У чергу надходить звіт розміром 768 КіБ.",
                8,
            )
        p.click("#fit")
        p.check("#walls")
        for t in range(16, 86, 3):
            self.step(
                t,
                "Зелені мітки позначають звіти, які надійшли до оператора за 30 секунд.",
            )
        p.click("#delivery summary")
        self.shot(
            "Розкриваємо журнал, щоб перевірити затримки доставки окремих звітів.", 26
        )
        p.click("#delivery summary")
        for t in range(86, 380, 11):
            self.step(
                t, "Після огляду останньої мітки планувальник веде Husky назад до бази."
            )
        p.click("#end")
        self.shot(
            "Звіряємо кількість знайдених, оглянутих і вчасно переданих об’єктів.", 33
        )
        self.options()

    def options(self):
        p = self.p
        self.open("02-relays", "/inspection.html#relays", "02  /  РЕТРАНСЛЯТОРИ")
        p.wait_for_selector("#facts b")
        p.click("#zero")
        self.shot(
            "У запасі є два ретранслятори. Кожен повинен мати робочий зв’язок із базою.",
            32,
        )
        for t in range(0, 18):
            self.step(t, n=3)
        p.locator("#events button").first.click()
        self.shot(
            "Перший вузол. GPR оцінив кількість відомих клітинок, які можуть отримати краще покриття.",
            34,
        )
        for t in range(21, 39):
            self.step(t, n=3)
        p.click("#demo")
        self.shot("Встановлення R2. Канал через вузол обмежений найслабшою ланкою.", 30)
        p.check("#signal")
        for t in range(40, 124, 4):
            self.step(
                t,
                "Графік порівнює вибраний канал із прямим. Червоні точки мають RSSI нижче −75 dBm.",
            )
        self.tab("results")
        for opt in ["off", "distance", "reactive", "predictive"]:
            p.select_option("#policy", opt)
            self.shot(
                "Усі чотири методи оцінюємо в тому самому цеху. Враховуємо вчасні звіти й тривалість слабкого сигналу.",
                18,
            )
        self.open("03-dynamics", "/inspection.html#motion", "03  /  ДИНАМІКА")
        p.wait_for_selector("#facts b")
        p.click("#zero")
        self.shot(
            "Помаранчевий навантажувач рухається в першій секції. Робот перевіряє шлях за локальним сканом.",
            28,
        )
        for t in range(0, 13, 2):
            self.step(t, n=5)
        self.step(
            13,
            "Промінь до бази перетинає зачинені ворота. Порівнюємо ту саму точку на 13-й секунді.",
            34,
        )
        for layer, caption in [
            (
                "clear",
                "Статична карта. Висота і колір показують рівень сигналу від бази.",
            ),
            (
                "now",
                "Зі змінами цеху. За воротами прямий сигнал у цій точці слабшає на 16 dB.",
            ),
            (
                "loss",
                "Висота показує додаткові втрати. Червоні ділянки зазнали найбільшого ослаблення.",
            ),
            (
                "prediction",
                "Робот отримує локальні виміри. Його прогноз GPR обмежений відкритою площею.",
            ),
            ("free", "Повертаємося до маршруту й положення рухомих об’єктів."),
        ]:
            p.select_option("#relief", layer)
            self.shot(caption, 38, 330)
        self.step(
            18,
            "Ворота зачинені. Раніше відомий прохід доведеться перевірити знову.",
            28,
        )
        for t in range(20, 55, 3):
            self.step(
                t,
                "Перевіряємо зміни на карті. Ворота відчиняються наприкінці інтервалу.",
            )
        for t in [54, 56, 58]:
            self.step(
                t,
                "Контейнер змінив місце. Зіставте розташування з попереднім кадром.",
                12,
            )
        p.select_option("#relief", "loss")
        for t in [80, 83, 84, 85, 88, 92, 99, 114, 115, 117]:
            self.step(
                t,
                "На 84-й секунді починається додаткове загасання на 24 dB. Воно триває 32 секунди.",
                7,
            )
        p.select_option("#relief", "now")
        p.select_option("#dynamic", "0")
        self.shot(
            "Контрольний проїзд із нерухомою геометрією та без тимчасового затухання.",
            30,
        )
        p.select_option("#dynamic", "1")
        p.uncheck("#walls")
        self.shot(
            "Вимикаємо підказки глядача. Лишаються тільки спостереження робота.", 28
        )
        self.open("04-network", "/inspection.html#network", "04  /  ДОСТАВКА ДАНИХ")
        p.wait_for_selector("#onboard")
        p.select_option("#policy", "off")
        p.click("#zero")
        self.shot(
            "Ліворуч — карта робота, праворуч — останні дані, які отримав оператор.", 32
        )
        for t in range(0, 230, 7):
            self.step(
                t, "Коли канал слабшає, збільшується черга, а карта оператора відстає."
            )
        p.click("#demo")
        self.shot(
            "Момент найбільшого відставання. Порівняйте час та кількість відомих клітинок під картами.",
            38,
        )
        at = float(p.input_value("#scrub"))
        for i in range(1, 22):
            self.step(
                at + i * 1.6,
                "Після відновлення каналу звіти мають пріоритет перед картою і відеопакетами.",
            )
        p.click("#end")
        p.click("#delivery summary")
        self.shot(
            "У журналі є доставлений із запізненням звіт. Він не додається до результату «вчасно».",
            37,
        )
        p.select_option("#policy", "predictive")
        self.shot(
            "Для порівняння переглядаємо підсумок із прогнозним розміщенням двох вузлів.",
            31,
        )
        self.open("05-energy", "/inspection.html#energy", "05  /  ЕНЕРГІЯ")
        p.wait_for_selector("#facts b")
        p.select_option("#power", "9-12")
        p.click("#zero")
        self.shot(
            "Доступні 9 Вт·год. Зелена крива — залишок, помаранчева — потреба на повернення.",
            30,
        )
        for t in range(1, 148, 5):
            self.step(
                t, "Враховуємо привід, повороти, сенсори, обчислення й радіоканал."
            )
        p.click("#demo")
        self.shot(
            "Пошук завершено за енергетичним резервом. Потрібно повернутися до бази.",
            28,
        )
        for t in range(150, 221, 3):
            self.step(
                t,
                "Зміна проходу подовжує зворотний маршрут. Резерву з 12 секундами запасу замало.",
            )
        p.click("#end")
        self.shot(
            "Husky не вистачило енергії до бази. Цей невдалий результат збережено.", 30
        )
        p.select_option("#power", "9-42")
        p.click("#demo")
        self.shot(
            "Збільшуємо запас на об’їзд до 42 секунд. Бюджет залишається 9 Вт·год.", 29
        )
        at = float(p.input_value("#scrub"))
        for i in range(1, 17):
            self.step(
                at + i * 2, "За більшого резерву робот раніше повертається з інспекції."
            )
        p.click("#end")
        self.shot("Цього разу Husky досягнув бази, але обстежив менше міток.", 28)
        self.tab("results")
        self.shot("Порівнюємо три профілі доступної енергії та запасу часу.", 33)

    def grid(self):
        # Intercept only the offline document. No backend data are replaced.
        p = self.p
        p.route(
            "**/grid-replay.html",
            lambda route: route.fulfill(
                path=str(ROOT / "research/grid-replay.html"), content_type="text/html"
            ),
        )
        self.open("12-grid", "/grid-replay.html", "ЗАПИСИ  /  СІТКА")
        self.shot(
            "Відкриваємо автономний програвач JSONL. Кожний рядок файлу описує крок планувальника.",
            30,
        )
        for method, name in [
            ("reactive", "Реактивна стратегія"),
            ("gpr_cost", "Оцінка вартості шляху з GPR"),
            ("learned", "Навчена політика"),
        ]:
            p.set_input_files(
                "#file",
                ROOT / ("research/grid-pilot/train/warehouse-b-" + method + ".jsonl"),
            )
            p.wait_for_timeout(320)
            end = float(p.locator("#step").get_attribute("max"))
            assert end > 0
            for i in range(16):
                self.step(
                    round(end * i / 15),
                    name
                    + " у сцені warehouse-b. Ліворуч — маршрут, праворуч — сигнал.",
                    14 if i in [0, 15] else 3,
                    "#step",
                )

    def advanced(self):
        p = self.p
        self.open("13-advanced", "/experiments.html", "АРХІВ  /  СКЛАДНІ МІСІЇ")
        p.click("[data-tab=replay]")
        for run, title in [
            (
                "20261212T150108Z-6e48cd12",
                "Рух до цілі з навченою політикою у сцені coverage09-a.",
            ),
            (
                "20261212T171907Z-667f8d97",
                "Активний збір вимірів у невизначених ділянках карти GPR.",
            ),
            (
                "20261212T172437Z-e5df0995",
                "Зміна позиції Tx, модель пакетів і стаціонарний ретранслятор.",
            ),
            (
                "20261212T172920Z-a6b9c754",
                "Місія зі строгим обмеженням часу слабкого сигналу. Фіксуємо невдачу.",
            ),
            (
                "20261212T173611Z-fc70fa2b",
                "Довгий маршрут із кількома цілями та навченою політикою.",
            ),
        ]:
            p.fill("#run-filter", run)
            p.click('[data-record="' + run + '"]')
            p.wait_for_function(
                "id=>window.experimentLab?.getReplay()?.manifest.experiment_id===id",
                arg=run,
            )
            p.select_option("#layer", "observations")
            p.click("#fit")
            for i in range(13):
                p.locator("#timeline").evaluate(
                    "(el,i)=>{el.value=+el.min+(el.max-el.min)*i/12;el.dispatchEvent(new Event('input'))}",
                    i,
                )
                self.shot(title, 16 if i in (0, 12) else 3, 110)

    def exploration(self):
        p = self.p
        self.open("16-exploration", "/exploration.html", "ДОСЛІДЖЕННЯ  /  120 ПРОГОНІВ")
        p.wait_for_selector("#facts, #ranking button")
        self.shot(
            "У цеху №41 порівнюємо дві точки огляду за однаковою частковою картою.", 30
        )
        p.click("#zero")
        p.uncheck("#walls")
        for t in range(0, 86, 4):
            self.step(t, "Робот бачить лише локальну геометрію та свої виміри.")
        p.click("#avoid")
        self.shot("Вибір між прогнозованим ризиком і числом нових клітинок.", 25)
        p.check("#walls")
        p.click("#view")
        self.shot("Висота поверхні кодує прогнозований RSSI.", 24)
        for layer, text in [
            ("std", "Невизначеність моделі."),
            ("truth", "Еталон Sionna RT доступний тільки глядачеві."),
            ("risk", "Ризик слабкого сигналу на видимій площі."),
        ]:
            p.select_option("#layer", layer)
            self.shot(text)
        p.click("#compare")
        for t in range(0, 390, 12):
            self.step(t, "П’ять стратегій відтворюються за одним годинником.")
        p.click("#end")
        p.select_option("#scene", "101")
        for limit in (5, 10, 20, 30):
            p.select_option("#limit", str(limit))
            p.wait_for_function(
                "(v)=>document.getElementById('ctitle').textContent.includes('до '+v+' с')",
                arg=limit,
            )
            p.click("#end")
            self.shot(
                "Цех №101. Порівнюємо відкриту площу за ліміту "
                + str(limit)
                + " с слабкого сигналу.",
                22,
            )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "chapters",
        nargs="+",
        choices=[
            "inspection",
            "options",
            "editor",
            "live",
            "manual",
            "research",
            "recordings",
            "campaign",
            "grid",
            "advanced",
            "exploration",
            "screen",
        ],
    )
    ap.add_argument("--url", default="http://127.0.0.1:8010")
    ap.add_argument("--chromium", default="/usr/bin/chromium")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pl:
        browser = pl.chromium.launch(
            executable_path=args.chromium,
            args=[
                "--no-sandbox",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
            ],
        )
        film = Film(
            browser.new_page(
                viewport={"width": 1536, "height": 864}, device_scale_factor=1.25
            ),
            args.url.rstrip("/"),
        )
        try:
            for chapter in args.chapters:
                getattr(film, chapter)()
        finally:
            film.close()
            browser.close()
