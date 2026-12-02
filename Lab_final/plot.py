import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter


DATA = Path("data")
PLOTS = Path("plots")
COLORS = {"list": "#55637a", "hash": "#075e53", "subvector": "#a2402b"}
NAMES = {"list": "Список", "hash": "Хеш-таблица", "subvector": "subvector"}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.labelcolor": "#263647",
    "text.color": "#1a2937",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": "#a7b1bb",
    "xtick.color": "#354556",
    "ytick.color": "#354556",
    "savefig.dpi": 240,
})


def read(name):
    with (DATA / name).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write(name, rows):
    with (DATA / name).open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def stats(values, label):
    return {
        f"median_{label}": median(values),
        f"min_{label}": min(values),
        f"max_{label}": max(values),
    }


def summarize_search(raw):
    groups = defaultdict(list)
    for row in raw:
        key = tuple(row[k] for k in ("experiment", "dataset", "query", "structure", "m"))
        groups[key].append(row)
    summary = {}
    for key, group in groups.items():
        row = group[0]
        result = {k: row[k] for k in ("experiment", "dataset", "query", "structure",
                  "n", "m", "alpha", "queries", "nonempty_buckets", "max_chain",
                  "mean_comparisons", "bucket_array_bytes")}
        result["repeats"] = len(group)
        result.update(stats([float(item["ns_per_query"]) for item in group], "ns_per_query"))
        summary[key] = result
    write("search_summary.csv", list(summary.values()))
    return summary


def summarize_rehash(raw):
    groups = defaultdict(list)
    for row in raw:
        groups[int(row["q"])].append(row)
    summary = {}
    for q, group in groups.items():
        result = {"q": q, "repeats": len(group)}
        for col in ("old_search_ns", "rehash_ns", "new_search_ns", "new_total_ns"):
            result.update(stats([float(item[col]) for item in group], col))
        deltas = [float(item["new_total_ns"]) - float(item["old_search_ns"]) for item in group]
        result.update(stats(deltas, "delta_ns"))
        result["faster_repeats"] = sum(delta < 0 for delta in deltas)
        summary[q] = result
    write("rehash_summary.csv", list(summary.values()))
    return summary


def errors(low, mid, high):
    return [[center - a for a, center in zip(low, mid)],
            [b - center for center, b in zip(mid, high)]]


def time_stats(rows):
    prefix = "ns_per_query"
    return tuple([float(row[f"{stat}_{prefix}"]) for row in rows]
                 for stat in ("min", "median", "max"))


def finish(fig, name):
    fig.savefig(PLOTS / f"{name}.png", bbox_inches="tight", pad_inches=0.12, facecolor="white")
    plt.close(fig)


def log_time(ax, ticks, limits):
    ax.set_yscale("log")
    ax.set_ylim(*limits)
    ax.yaxis.set_major_locator(FixedLocator(ticks))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda t, _: f"{t:g}"))
    ax.yaxis.set_minor_formatter(NullFormatter())
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)


def plot_distribution(summary):
    cases = [
        ("spread", "hit", "Разнесены\nпопадание"),
        ("spread", "miss_same_bucket", "Разнесены\nпромах"),
        ("collision", "hit", "Одна цепочка\nпопадание"),
        ("collision", "miss_same_bucket", "Одна цепочка\nпромах в 0"),
        ("collision", "miss_empty_bucket", "Одна цепочка\nпромах в 1"),
    ]
    fig, ax = plt.subplots(figsize=(8.1, 3.55), layout="constrained")
    lower, upper = [], []
    for index, name in enumerate(NAMES):
        rows = [summary[("distribution", dataset, query, name, "1024")] for dataset, query, _ in cases]
        low, mid, high = time_stats(rows)
        lower.extend(low)
        upper.extend(high)
        x = [i + (index - 1) * 0.23 for i in range(len(cases))]
        ax.bar(x, mid, width=0.19, color=COLORS[name], label=NAMES[name])
        ax.errorbar(x, mid, yerr=errors(low, mid, high), fmt="none",
                    ecolor="#202a33", elinewidth=0.8, capsize=2.3)
    log_time(ax, [1, 3, 10, 30, 100, 300, 1000, 3000, 10000],
             (min(lower) * 0.75, max(upper) * 1.25))
    ax.set_xticks(range(len(cases)), [label for _, _, label in cases])
    ax.set_ylabel("Время, нс/запрос")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=False)
    finish(fig, "01_distribution")


def plot_bucket_count(summary, raw, query, name):
    counts = [64, 256, 1024, 4096, 8192]
    fig, ax = plt.subplots(figsize=(8.1, 2.75), layout="constrained")
    lower, upper = [], []
    for structure, linestyle in (("list", "--"), ("subvector", ":"), ("hash", "-")):
        if structure == "hash":
            low, mid, high = time_stats(
                [summary[("bucket_count", "random", query, structure, str(m))] for m in counts]
            )
            lower.extend(low)
            upper.extend(high)
            ax.errorbar(counts, mid, yerr=errors(low, mid, high), color=COLORS[structure],
                        marker="o", linewidth=1.8, capsize=3, label=NAMES[structure], zorder=3)
        else:
            values = [float(row["ns_per_query"]) for row in raw if row["experiment"] == "bucket_count"
                      and row["query"] == query and row["structure"] == structure]
            baseline = median(values)
            lower.append(baseline)
            upper.append(baseline)
            ax.axhline(baseline, color=COLORS[structure], linestyle=linestyle,
                       linewidth=1.9, label=NAMES[structure])
    log_time(ax, [3, 5, 10, 30, 100, 300, 1000, 3000, 10000],
             (min(lower) * 0.72, max(upper) * 1.35))
    ax.set_xscale("log", base=2)
    ax.set_xticks(counts, [str(m) for m in counts])
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.set_xlabel("Число корзин M")
    ax.set_ylabel("Время, нс/запрос")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=False)
    finish(fig, name)


def plot_rehash(summary):
    fig, (ax, delta_ax) = plt.subplots(2, 1, figsize=(8.1, 5.35), layout="constrained")
    for label, col, color in [
        ("Поиск при M = 256", "old_search_ns", "#55637a"),
        ("Перестроение и поиск при M = 4096", "new_total_ns", "#075e53"),
    ]:
        low, mid, high = tuple([summary[q][f"{stat}_{col}"] / 1000 for q in summary]
                               for stat in ("min", "median", "max"))
        ax.errorbar(list(summary), mid, yerr=errors(low, mid, high), marker="o",
                    markersize=3.5, color=color, capsize=2.5, label=label)
    ax.set_xscale("log", base=2)
    ax.set_xticks([16, 64, 256, 1024, 4096, 16384], ["16", "64", "256", "1024", "4096", "16384"])
    ax.set_yscale("log")
    ax.set_xlabel("Число запросов Q")
    ax.set_ylabel("Суммарное время, мкс")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2, frameon=False, fontsize=8.3)
    ax.grid(axis="y", alpha=0.25)

    q_values = [q for q in summary if 128 <= q <= 2048]
    low, mid, high = tuple([summary[q][f"{stat}_delta_ns"] / 1000 for q in q_values]
                           for stat in ("min", "median", "max"))
    delta_ax.axhline(0, color="#7a8490", linewidth=1)
    delta_ax.errorbar(q_values, mid, yerr=errors(low, mid, high), marker="o",
                      color="#a2402b", capsize=3, zorder=3)
    delta_ax.set_xscale("log", base=2)
    delta_ax.set_xticks(q_values, [str(q) for q in q_values])
    delta_ax.xaxis.set_minor_formatter(NullFormatter())
    delta_ax.set_ylabel("Разность времён, мкс")
    delta_ax.set_xlabel("Число запросов Q (фрагмент)")
    delta_ax.grid(axis="y", alpha=0.25)
    finish(fig, "04_rehash")


if __name__ == "__main__":
    PLOTS.mkdir(exist_ok=True)
    raw = read("search_runs.csv")
    rehash = summarize_rehash(read("rehash_runs.csv"))
    summary = summarize_search(raw)
    plot_distribution(summary)
    plot_bucket_count(summary, raw, "hit", "02_bucket_count_hit")
    plot_bucket_count(summary, raw, "miss", "03_bucket_count_miss")
    plot_rehash(rehash)
