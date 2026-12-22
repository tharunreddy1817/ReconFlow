import json

from pathlib import Path

import matplotlib.pyplot as plt

import numpy as np


RESULTS_DIR = Path("data/results/matching")

FIGURES_DIR = Path("docs/evaluation/figures")


MATCHERS = [
    "EXACT",
    "FUZZY",
    "SEMANTIC",
    "HYBRID",
]


COLORS = {
    "EXACT": "#64748b",
    "FUZZY": "#2563eb",
    "SEMANTIC": "#d97706",
    "HYBRID": "#059669",
}

def load_json(path: Path) -> dict:

    if not path.is_file():

        raise FileNotFoundError(
            f"Evaluation report not found: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8",
    ) as file:

        return json.load(file)


def load_results() -> tuple[dict, dict]:

    baseline_report = load_json(
        RESULTS_DIR / "test_baseline_all.json"
    )

    baseline = baseline_report["matchers"]

    calibrated = {
        "EXACT": baseline["EXACT"]
    }

    for matcher in MATCHERS[1:]:

        name = matcher.lower()

        report = load_json(
            RESULTS_DIR / f"test_{name}_{name}.json"
        )

        if report["dataset_split"] != "TEST":

            raise ValueError(
                f"{matcher} report is not a test report."
            )

        if report["total_cases"] != baseline_report["total_cases"]:

            raise ValueError(
                "Inconsistent evaluation dataset sizes."
            )

        calibrated[matcher] = report["matchers"][matcher]

    return baseline, calibrated

def save_figure(
    fig,
    filename: str,
):

    FIGURES_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = FIGURES_DIR / filename

    fig.tight_layout()

    fig.savefig(
        output_path,
        dpi=200,
        bbox_inches="tight",
    )

    plt.close(fig)

    print(f"Saved: {output_path}")

def plot_matching_performance(results: dict):

    metrics = [
        ("precision", "Precision"),
        ("recall", "Recall"),
        ("f1_score", "F1 Score"),
    ]

    positions = np.arange(len(metrics))

    width = 0.18

    fig, ax = plt.subplots(
        figsize=(11, 6)
    )

    for index, matcher in enumerate(MATCHERS):

        overall = results[matcher]["overall_metrics"]

        values = [
            overall[key] * 100
            for key, _ in metrics
        ]

        offset = (
            index - (len(MATCHERS) - 1) / 2
        ) * width

        bars = ax.bar(
            positions + offset,
            values,
            width=width,
            label=matcher,
            color=COLORS[matcher],
        )

        ax.bar_label(
            bars,
            fmt="%.1f",
            fontsize=8,
            padding=3,
        )

    ax.set_xticks(
        positions,
        [label for _, label in metrics],
    )

    ax.set_ylabel("Score (%)")

    ax.set_ylim(0, 115)

    ax.set_title(
        "Held-Out Product Matching Performance"
    )

    ax.legend(
        loc="upper center",
        ncol=4,
    )

    ax.grid(
        axis="y",
        alpha=0.2,
    )

    ax.set_axisbelow(True)

    save_figure(
        fig,
        "matching_performance.png",
    )

def plot_calibration_improvement(
    baseline: dict,
    calibrated: dict,
):

    matchers = MATCHERS[1:]

    positions = np.arange(len(matchers))

    width = 0.35

    before = [
        baseline[matcher]["overall_metrics"]["recall"] * 100
        for matcher in matchers
    ]

    after = [
        calibrated[matcher]["overall_metrics"]["recall"] * 100
        for matcher in matchers
    ]

    fig, ax = plt.subplots(
        figsize=(10, 6)
    )

    baseline_bars = ax.bar(
        positions - width / 2,
        before,
        width,
        label="Baseline",
        color="#94a3b8",
    )

    calibrated_bars = ax.bar(
        positions + width / 2,
        after,
        width,
        label="Calibrated",
        color="#2563eb",
    )

    ax.bar_label(
        baseline_bars,
        fmt="%.1f%%",
        padding=3,
    )

    ax.bar_label(
        calibrated_bars,
        fmt="%.1f%%",
        padding=3,
    )

    ax.set_xticks(
        positions,
        matchers,
    )

    ax.set_ylabel("Recall (%)")

    ax.set_ylim(0, 105)

    ax.set_title(
        "Impact of Threshold and Weight Calibration"
    )

    ax.legend()

    ax.grid(
        axis="y",
        alpha=0.2,
    )

    ax.set_axisbelow(True)

    save_figure(
        fig,
        "calibration_improvement.png",
    )

def plot_category_performance(results: dict):

    categories = sorted(
        category
        for category, metrics
        in results["EXACT"]["category_metrics"].items()
        if metrics["matchable_cases"] > 0
    )

    matrix = np.array([
        [
            results[matcher]["category_metrics"]
            [category]["recall"] * 100
            for matcher in MATCHERS
        ]
        for category in categories
    ])

    fig, ax = plt.subplots(
        figsize=(10, 7)
    )

    image = ax.imshow(
        matrix,
        cmap="Blues",
        vmin=0,
        vmax=100,
        aspect="auto",
    )

    ax.set_xticks(
        range(len(MATCHERS)),
        MATCHERS,
    )

    ax.set_yticks(
        range(len(categories)),
        [
            category.replace("_", " ").title()
            for category in categories
        ],
    )

    for row in range(len(categories)):

        for column in range(len(MATCHERS)):

            value = matrix[row, column]

            ax.text(
                column,
                row,
                f"{value:.1f}%",
                ha="center",
                va="center",
                color=(
                    "white"
                    if value >= 65
                    else "black"
                ),
            )

    fig.colorbar(
        image,
        ax=ax,
        label="Recall (%)",
    )

    ax.set_title(
        "Matching Recall by Description Variation"
    )

    save_figure(
        fig,
        "category_performance.png",
    )

def plot_matching_safety(results: dict):

    correct = [
        results[matcher]["overall_metrics"]["true_positives"]
        for matcher in MATCHERS
    ]

    missed = [
        results[matcher]["overall_metrics"]["false_negatives"]
        for matcher in MATCHERS
    ]

    unsafe = [
        results[matcher]["overall_metrics"]["unsafe_acceptances"]
        for matcher in MATCHERS
    ]

    positions = np.arange(len(MATCHERS))

    fig, ax = plt.subplots(
        figsize=(10, 6)
    )

    correct_bars = ax.bar(
        positions,
        correct,
        label="Correct product matches",
        color="#059669",
    )

    missed_bars = ax.bar(
        positions,
        missed,
        bottom=correct,
        label="Missed correct matches",
        color="#94a3b8",
    )

    ax.bar_label(
        correct_bars,
        label_type="center",
        color="white",
    )

    ax.bar_label(
        missed_bars,
        label_type="center",
    )

    for index, count in enumerate(unsafe):

        ax.text(
            index,
            correct[index] + missed[index] + 8,
            f"Unsafe: {count}",
            ha="center",
            color=(
                "#dc2626"
                if count > 0
                else "#059669"
            ),
        )

    ax.set_xticks(
        positions,
        MATCHERS,
    )

    ax.set_ylim(0, 290)

    ax.set_ylabel("Matchable evaluation cases")

    ax.set_title(
        "Correct Matches, Missed Matches and Unsafe Acceptances"
    )

    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, -0.17),
        ncol=2,
    )

    save_figure(
        fig,
        "matching_safety.png",
    )

def plot_matching_latency(results: dict):

    values = [
        results[matcher]["overall_metrics"]["average_latency_ms"]
        for matcher in MATCHERS
    ]

    fig, ax = plt.subplots(
        figsize=(10, 5)
    )

    bars = ax.barh(
        MATCHERS,
        values,
        color=[
            COLORS[matcher]
            for matcher in MATCHERS
        ],
    )

    ax.set_xscale("log")

    ax.bar_label(
        bars,
        labels=[
            f"{value:.3f} ms"
            for value in values
        ],
        padding=5,
    )

    ax.set_xlim(
        min(values) / 2,
        max(values) * 4,
    )

    ax.set_xlabel(
        "Average latency (ms, logarithmic scale)"
    )

    ax.set_title(
        "Held-Out Matching Latency Comparison"
    )

    ax.grid(
        axis="x",
        alpha=0.2,
    )

    ax.set_axisbelow(True)

    save_figure(
        fig,
        "matching_latency.png",
    )

def main():

    baseline, calibrated = load_results()

    print("\nRECONFLOW MATCHING VISUALIZATIONS")
    print("=" * 60)

    plot_matching_performance(calibrated)

    plot_calibration_improvement(
        baseline,
        calibrated,
    )

    plot_category_performance(calibrated)

    plot_matching_safety(calibrated)

    plot_matching_latency(calibrated)

    print("\nAll evaluation figures generated.")


if __name__ == "__main__":

    main()
