import argparse
import csv
from pathlib import Path
from statistics import median

from matplotlib import get_data_path
from PIL import Image as RasterImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, Paragraph, Table, TableStyle


ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--input-dir", type=Path, default=ROOT)
parser.add_argument("--output", type=Path, default=ROOT / "build" / "Lab5_Report.pdf")
args = parser.parse_args()
LAB = args.input_dir.resolve()
DEST = args.output
DEST.parent.mkdir(parents=True, exist_ok=True)
FONT = Path(get_data_path()) / "fonts" / "ttf"
for name, filename in [
    ("Body", "DejaVuSans.ttf"), ("BodyBold", "DejaVuSans-Bold.ttf"),
    ("TextItalic", "DejaVuSans-Oblique.ttf"),
]:
    pdfmetrics.registerFont(TTFont(name, str(FONT / filename)))
pdfmetrics.registerFontFamily("Body", normal="Body", bold="BodyBold", italic="TextItalic", boldItalic="BodyBold")

INK = colors.HexColor("#172739")
MUTED = colors.HexColor("#43566a")
GREEN = colors.HexColor("#075e53")
BORDER = colors.HexColor("#cdd8df")
LIGHT = colors.HexColor("#edf5f3")
SOFT = colors.HexColor("#f3f6f8")
WHITE = colors.white
W, H = A4
LEFT = 48
RIGHT = W - LEFT
WIDTH = RIGHT - LEFT

STYLES = {
    "body": ParagraphStyle("body", fontName="Body", fontSize=10.25, leading=15.0, textColor=INK),
    "small": ParagraphStyle("small", fontName="Body", fontSize=8.5, leading=12.3, textColor=MUTED),
    "caption": ParagraphStyle("caption", fontName="Body", fontSize=8.6, leading=12.5, textColor=MUTED),
    "section": ParagraphStyle("section", fontName="BodyBold", fontSize=13.0, leading=18, textColor=GREEN),
    "title": ParagraphStyle("title", fontName="BodyBold", fontSize=24, leading=30, textColor=INK),
    "cell": ParagraphStyle("cell", fontName="Body", fontSize=8.15, leading=11.7, textColor=INK),
    "head": ParagraphStyle("head", fontName="BodyBold", fontSize=8.15, leading=11.4, textColor=GREEN),
    "number": ParagraphStyle("number", fontName="Body", fontSize=8.15, leading=11.7, textColor=INK, alignment=TA_RIGHT),
    "num_head": ParagraphStyle("num_head", fontName="BodyBold", fontSize=8.15, leading=11.4, textColor=GREEN, alignment=TA_RIGHT),
}


def rows(filename):
    with (LAB / "data" / filename).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def fmt(value, precision=1):
    return f"{float(value):,.{precision}f}".replace(",", "\u00a0").replace(".", ",")


def integer(value):
    return fmt(value, 0)


def time(row, stat="median"):
    return float(row[f"{stat}_ns_per_query"])


def interval(row, precision=1):
    return f"{fmt(time(row, 'min'), precision)}–{fmt(time(row, 'max'), precision)}"


search_summary = {
    (r["dataset"], r["query"], r["structure"], int(r["m"])): r
    for r in rows("search_summary.csv")
}
rehash_summary = {int(r["q"]): {k: float(v) for k, v in r.items()}
                  for r in rows("rehash_summary.csv")}
counts = (64, 256, 1024, 4096, 8192)
structures = ("list", "hash", "subvector")
raw = rows("search_runs.csv")


def sweep(query, m, structure="hash"):
    return search_summary["random", query, structure, m]


def pooled(query, structure):
    return median(float(r["ns_per_query"]) for r in raw if
                  r["dataset"] == "random" and r["query"] == query and r["structure"] == structure)


def distribution(dataset, query, structure="hash"):
    return search_summary[dataset, query, structure, 1024]


def micro(row, column):
    return float(row[column]) / 1000


class Report:
    def __init__(self):
        self.c = canvas.Canvas(str(DEST), pagesize=A4)
        self.c.setTitle("Лабораторная работа № 5. Поиск в списке и хеш-таблице")
        self.c.setAuthor("Денис Дмитриев")
        self.page = 0
        self.y = 0

    def start(self, title, subhead=""):
        self.page += 1
        self.c.setFont("BodyBold", 8)
        self.c.setFillColor(GREEN)
        self.c.drawString(LEFT, H - 38, "ЛАБОРАТОРНАЯ РАБОТА № 5")
        self.c.setFont("Body", 8)
        self.c.setFillColor(MUTED)
        self.c.drawRightString(RIGHT, H - 38, "Денис Дмитриев")
        self.c.setStrokeColor(BORDER)
        self.c.setLineWidth(0.6)
        self.c.line(LEFT, H - 49, RIGHT, H - 49)
        self.y = H - 65
        self.p(title, "title", 8)
        if subhead:
            self.p(subhead, "small", 15)

    def p(self, text, style="body", gap=8):
        p = Paragraph(text, STYLES[style])
        _, h = p.wrap(WIDTH, self.y)
        p.drawOn(self.c, LEFT, self.y - h)
        self.y -= h + gap

    def section(self, title):
        self.y -= 4
        self.p(title, "section", 6)

    def table(self, headings, data, widths, numeric=()):
        rendered = []
        for i, row in enumerate([headings, *data]):
            rendered.append([
                Paragraph(str(cell), STYLES[("num_head" if j in numeric else "head") if i == 0
                                            else ("number" if j in numeric else "cell")])
                for j, cell in enumerate(row)
            ])
        t = Table(rendered, colWidths=widths)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, SOFT]),
            ("TOPPADDING", (0, 0), (-1, -1), 5.3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5.3),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, BORDER),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        _, h = t.wrap(WIDTH, self.y)
        t.drawOn(self.c, LEFT, self.y - h)
        self.y -= h + 8

    def image(self, name, max_height):
        path = LAB / "plots" / f"{name}.png"
        with RasterImage.open(path) as raster:
            w, h = raster.size
        image_width = min(WIDTH, max_height * w / h)
        image_height = image_width * h / w
        image = Image(str(path), width=image_width, height=image_height)
        image.drawOn(self.c, LEFT + (WIDTH - image_width) / 2, self.y - image_height)
        self.y -= image_height + 5

    def end(self):
        if self.y < 55:
            raise ValueError(f"Page {self.page} exceeds content area by {55 - self.y:.1f} pt")
        self.c.setStrokeColor(BORDER)
        self.c.line(LEFT, 44, RIGHT, 44)
        self.c.setFillColor(MUTED)
        self.c.setFont("Body", 8)
        self.c.drawString(LEFT, 28, "Поиск по ID датчика")
        self.c.drawRightString(RIGHT, 28, f"{self.page} / 5")
        self.c.showPage()


r = Report()
r.start("Поиск в списке<br/>и хеш-таблице", "Структуры данных · Сравнение с subvector · Перестроение хеш-таблицы")
r.p("Датчик задаётся парой <b>(ID, показание)</b>. Исследуем, сколько сравнений и времени нужно "
    "для поиска записи, как влияют распределение ключей и число корзин и когда окупается их увеличение.")
r.section("Как устроены структуры")
r.table(["Структура", "Что происходит при поиске"], [
    ["Односвязный список", "Узлы хранят ID, показание и указатель. Вставка идёт в голову, "
     "поиск проверяет узлы последовательно."],
    ["Хеш-таблица с цепочками", "Вычисляет номер корзины k % M. Затем проверяет полный ID "
     "в списке выбранной корзины. Коллизия возникает, если два разных ключа дают одну корзину."],
    ["subvector (пункт со звёздочкой)", "Пара занимает два соседних int в массиве из лабораторной № 4. "
     "Обход идёт с конца, поэтому ключи проверяются в том же порядке, что и в списке."],
], [144, WIDTH - 144])
r.p("<b>Заполнение</b> α = N/M — средняя длина цепочки с учётом пустых корзин. "
    "При попадании считаем позицию ключа в цепочке от её головы. При промахе проверяем всю цепочку. "
    "Если позиции всех N ключей равновероятны, список делает в среднем (N + 1)/2 сравнений при попадании "
    "и N при промахе. У subvector те же числа.")
r.p("Если в корзине j находится L<sub>j</sub> записей, попадания в неё требуют от 1 до L<sub>j</sub> "
    "сравнений. При равной частоте запросов к каждому сохранённому ключу среднее по таблице равно "
    "Σ L<sub>j</sub>(L<sub>j</sub> + 1)/(2N). При промахах длина каждой цепочки входит в среднее с весом, "
    "равным доле запросов к этой корзине.")
r.section("Проверки и методика")
r.p("Самопроверка проверяет повторную вставку, сохранение выходного аргумента при промахе, удаление "
    "середины, головы и последнего узла. При M = 4 ключи 1, 5 и 9 образуют цепочку 9 → 5 → 1. "
    "Поиски 9, 1, 13 и 2 требуют соответственно 1, 3, 3 и 0 сравнений.")
r.p("В опытах 1 и 2 структуры получают одинаковые данные и серии по <b>65 536 запросов</b>. "
    "При попаданиях каждый ключ встречается одинаковое число раз. Сравнения считаются отдельным проходом. "
    "Замеряется вся серия через std::chrono::steady_clock, без подготовки и вывода. Для каждого случая "
    "выполнено 7 повторов с изменением порядка структур. Проверяются число попаданий и сумма показаний. "
    "На графиках показаны медианы и диапазон от минимума до максимума.")
platform = ("g++ 14.2.0, C++17, -O2, Intel Xeon Platinum 8573C, Linux x86-64."
            if LAB == ROOT else "Стандарт сборки C++17, оптимизация -O2.")
r.p(f"<b>Воспроизводимость.</b> {platform} "
    "Начальное значение генератора std::mt19937 — 502026. Точный случайный набор и порядок запросов "
    "приложены в CSV. В архиве используется реализация "
    '<link href="https://github.com/Zawerdq/DmitrievDenis504-1/tree/8272cba3c21b1d195614d97b353772a306216bdb/Lab4" '
    'color="#075e53"><u>subvector из Lab4</u></link>.', "small")
r.end()

r.start("Одинаковое α, разные цепочки", "Опыт 1 · N = M = 1024, поэтому α = 1 в обоих наборах")
r.p("<b>Прогноз.</b> Для ключей i корзины содержат по одной записи. Для ключей i·M все 1024 записи "
    "попадут в корзину 0, остальные 1023 корзины будут пустыми. При попадании ожидаем соответственно "
    "1 и 512,5 сравнения, при промахе в те же корзины — 1 и 1024. Запрос i·M + 1 попадает в пустую "
    "корзину 1 и даёт 0 сравнений. При добавлении N·M остаток ключа по модулю M сохраняется.")
r.image("01_distribution", 219)
r.p("<b>Рис. 1.</b> Время поиска на логарифмической шкале. Вертикальные отрезки показывают минимум и "
    "максимум из семи повторов.", "caption")
dist_cases = [
    ("Разнесены, попадание", "spread", "hit"), ("Разнесены, промах", "spread", "miss_same_bucket"),
    ("Одна цепочка, попадание", "collision", "hit"),
    ("Одна цепочка, промах в 0", "collision", "miss_same_bucket"),
    ("Одна цепочка, промах в 1", "collision", "miss_empty_bucket"),
]
r.table(["Запрос", "Сравнений<br/>в таблице", "Список<br/>нс/запрос", "Хеш-таблица<br/>нс/запрос", "subvector<br/>нс/запрос"],
        [[label, fmt(distribution(ds, q)["mean_comparisons"]), *[fmt(time(distribution(ds, q, st)))
          for st in structures]] for label, ds, q in dist_cases],
        [177, 73, 80, 86, WIDTH - 416], numeric=(1, 2, 3, 4))
spread = distribution("spread", "hit")
collide = distribution("collision", "hit")
collide_miss = distribution("collision", "miss_same_bucket")
empty = distribution("collision", "miss_empty_bucket")
r.p("При одном и том же α попадание заняло "
    f"<b>{fmt(time(spread))} нс</b> ({interval(spread)}) при разнесённых ключах и "
    f"<b>{fmt(time(collide))} нс</b> ({interval(collide)}) при одной цепочке. "
    f"В той же таблице промах в корзину 0 занял {fmt(time(collide_miss))} нс, в корзину 1 — "
    f"{fmt(time(empty))} нс. Даже для пустой корзины в замер входят вычисление остатка, проверка головы "
    "и переход к следующему запросу.")
linked = distribution("collision", "hit", "list")
linked_overlap = (time(linked, "min") <= time(collide, "max")
                  and time(collide, "min") <= time(linked, "max"))
interval_result = "перекрывается с диапазоном таблицы" if linked_overlap else "отличается от диапазона таблицы"
r.p(f"При попадании в длинную цепочку медиана списка составила {fmt(time(linked))} нс. "
    f"Его диапазон ({interval(linked)} нс) {interval_result}. В обеих структурах "
    "такие попадания проходят через одни и те же позиции цепочки.")
r.end()

r.start("Время поиска при разных M", "Опыт 2 · Одни и те же 4096 уникальных случайных ID из диапазона 0…999 999")
r.p("<b>Прогноз.</b> При примерно равномерном распределении остатков рост M сокращает цепочки. "
    "Для промахов ожидаем около α сравнений. Для равномерных попаданий у каждого другого ключа "
    "вероятность совпасть по корзине около 1/M. В среднем половина коллизий расположена перед искомым ключом, "
    "поэтому прогноз — 1 + (N − 1)/(2M) сравнений.")
r.image("02_bucket_count_hit", 181)
r.p("<b>Рис. 2.</b> Попадания. Горизонтальные линии — медианы всех 35 повторов для каждой структуры без "
    "корзин. Оси логарифмические.", "caption", 9)
r.image("03_bucket_count_miss", 181)
r.p("<b>Рис. 3.</b> Промахи. Ключи выбраны из того же диапазона, при этом их нет среди вставленных. "
    "Отрезки у точек показывают минимум и максимум из семи повторов.", "caption")
r.p("В обоих графиках ось времени показывает <b>наносекунды на один запрос</b>. Измеряется время серии, "
    "которое затем делится на 65 536. Точки разных M соответствуют одному и тому же порядку запросов.", "small")
r.end()

r.start("Что дали дополнительные корзины", "Продолжение опыта 2 · Статистика цепочек, время и память")
r.table(["M", "α", "Непустых<br/>корзин", "Макс.<br/>цепочка", "Сравнений<br/>попадание", "Сравнений<br/>промах",
         "Массив<br/>корзин, байт"],
        [[m, fmt(sweep("hit", m)["alpha"], 1), sweep("hit", m)["nonempty_buckets"],
          sweep("hit", m)["max_chain"], fmt(sweep("hit", m)["mean_comparisons"], 2),
          fmt(sweep("miss", m)["mean_comparisons"], 2), integer(sweep("hit", m)["bucket_array_bytes"])]
         for m in counts],
        [47, 43, 69, 62, 88, 87, WIDTH - 396], numeric=range(7))
r.table(["M", "Попадание, нс/запрос", "Промах, нс/запрос"],
        [[m, f"{fmt(time(sweep('hit', m)))} [{interval(sweep('hit', m))}]",
          f"{fmt(time(sweep('miss', m)))} [{interval(sweep('miss', m))}]"] for m in counts],
        [64, 218, WIDTH - 282], numeric=range(3))
r.p("В квадратных скобках — минимум и максимум из семи повторов.", "caption")
r.section("Эффект роста M")
r.p(f"От M = 64 к M = 4096 время попадания упало с {fmt(time(sweep('hit', 64)))} до "
    f"{fmt(time(sweep('hit', 4096)))} нс, время промаха — с {fmt(time(sweep('miss', 64)))} до "
    f"{fmt(time(sweep('miss', 4096)))} нс. Максимальная цепочка уменьшилась с 89 до 6, "
    "среднее число сравнений при попадании — с 33,18 до 1,49, а при промахе — с 63,97 до 1,00. "
    "Числа близки к прогнозу для равномерного распределения ключей и запросов.")
overlap = {kind: time(sweep(kind, 8192), "max") >= time(sweep(kind, 4096), "min")
           for kind in ("hit", "miss")}
if overlap == {"hit": False, "miss": True}:
    effect = "Переход от 4096 к 8192 корзинам дал заметный выигрыш на попаданиях. На промахах медиана тоже ниже, но диапазоны повторов перекрываются."
elif overlap == {"hit": False, "miss": False}:
    effect = "Переход от 4096 к 8192 корзинам дал заметный выигрыш в обеих сериях, диапазоны повторов разошлись."
elif overlap == {"hit": True, "miss": False}:
    effect = "При переходе от 4096 к 8192 корзинам диапазоны попаданий перекрываются. На промахах выигрыш заметен во всех повторах."
else:
    effect = "При переходе от 4096 к 8192 корзинам интервалы повторов перекрываются, поэтому дополнительный выигрыш менее определён."
r.p(f"{effect} Один объект списка занимает 8 байт. Поэтому 4096 корзин занимают 32 768 байт (32 КиБ), "
    "а 8192 — 65 536 байт (64 КиБ). Это объём самих объектов корзин, память узлов выделяется отдельно.")
r.section("Почему subvector быстрее списка")
r.p(f"При N = 4096 список и массив выполняют по 2048,5 сравнения при попадании и 4096 при промахе. "
    f"Медианы для попаданий — {fmt(pooled('hit', 'list'))} и {fmt(pooled('hit', 'subvector'))} нс, "
    f"для промахов — {fmt(pooled('miss', 'list'))} и {fmt(pooled('miss', 'subvector'))} нс. "
    "Соседние записи массива лежат в непрерывной памяти и эффективно "
    "загружаются в кэш. В списке адрес следующей записи нужно сначала прочитать из текущего узла. "
    "Сложность обоих обходов линейна по N при промахах и в среднем при равномерных попаданиях.")
r.end()

r.start("Когда окупается перестроение", "Опыт 3 · Из 256 в 4096 корзин · В каждой серии поровну попаданий и промахов")
r.p("<b>Прогноз.</b> Чем длиннее серия Q, тем больше суммарная экономия на поиске. Если перестроение стоит R, "
    "а среднее время запроса уменьшилось с t<sub>стар</sub> до t<sub>нов</sub>, условие окупаемости — "
    "Q·(t<sub>стар</sub> − t<sub>нов</sub>) &gt; R. При rehash выделяется новый массив корзин, а уже "
    "существующие узлы перепривязываются по новым остаткам. После каждого повтора проверяются все записи.")
r.image("04_rehash", 311)
r.p("<b>Рис. 4.</b> Сверху — суммарное время двух сценариев (логарифмические оси). Снизу — разность "
    "«перестроение + новый поиск − старый поиск» внутри каждого повтора. Точки ниже нуля означают экономию.", "caption")
large_q = [q for q in rehash_summary if q >= 4096]
old_per_query = median(rehash_summary[q]["median_old_search_ns"] / q for q in large_q)
new_per_query = median(rehash_summary[q]["median_new_search_ns"] / q for q in large_q)
cost = median(float(r["rehash_ns"]) for r in rows("rehash_runs.csv"))
probe_q = sorted(rehash_summary)
first_majority = next((q for q in probe_q if rehash_summary[q]["faster_repeats"] >= 4), None)
first_all = next((q for q in probe_q if rehash_summary[q]["faster_repeats"] == 7), None)
stable = next((q for q in probe_q if all(rehash_summary[k]["faster_repeats"] == 7 for k in probe_q if k >= q)), None)
result = f"Медианное время самого перестроения составило <b>{fmt(cost / 1000)} мкс</b>. "
if old_per_query > new_per_query:
    estimate = cost / (old_per_query - new_per_query)
    result += f"Оценка по большим сериям даёт около <b>{integer(estimate)} запросов</b>. "
if first_majority is not None:
    wins = integer(rehash_summary[first_majority]["faster_repeats"])
    result += f"При Q = {integer(first_majority)} выигрыш впервые получен в большинстве повторов ({wins} из 7). "
if first_all is not None:
    result += f"При Q = {integer(first_all)} выигрыш впервые получен во всех семи повторах. "
    if stable == first_all:
        result += "На всех следующих проверенных точках выигрыш сохранился. "
    elif stable is not None:
        result += f"Начиная с Q = {integer(stable)} выигрыш сохранялся во всех повторах. "
at = rehash_summary[4096]
r.p(result + "При Q = 4096 медианы суммарного времени составили "
    f"{fmt(micro(at, 'median_old_search_ns'))} мкс без перестроения и "
    f"{fmt(micro(at, 'median_new_total_ns'))} мкс с перестроением.")
r.section("Ответ на исследовательский вопрос")
r.p("Таблица ускоряет поиск, когда запросы в основном попадают в короткие цепочки. "
    "При всех ключах в одной корзине таблица делает столько же сравнений, сколько список. "
    "При случайных ключах рост числа корзин сокращает цепочки и ускоряет поиск ценой дополнительной памяти. "
    "Окупаемость rehash зависит от экономии на запрос и длины серии.")
r.end()
r.c.save()
