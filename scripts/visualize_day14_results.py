import json
import hashlib

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np


ROOT_DIR = Path(__file__).resolve().parents[1]

SOURCE = (
    ROOT_DIR / "data" / "results"
    / "day14_benchmark_final.json"
)

FIGURE_DIR = ROOT_DIR / "docs" / "figures" / "day14"

TABLE_PATH = ROOT_DIR / "docs" / "day14_benchmark_tables.md"

COLORS = ["#2563EB", "#14B8A6", "#F59E0B", "#DC2626"]


def configure_style():

    plt.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 200,
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titleweight": "bold",
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.alpha": 0.2,
    })


def save_figure(fig, filename):

    path = FIGURE_DIR / filename

    fig.savefig(
        path,
        bbox_inches="tight",
        facecolor="white",
    )

    plt.close(fig)

    print("Generated:", path.name)

    return path


def grouped_chart(labels, series, title, ylabel, filename):

    fig, ax = plt.subplots(figsize=(10, 5))

    positions = np.arange(len(labels))

    width = 0.8 / len(series)

    for i, (name, values) in enumerate(series.items()):

        offset = (i - (len(series) - 1) / 2) * width

        bars = ax.bar(
            positions + offset,
            values,
            width=width,
            color=COLORS[i],
            label=name,
        )

        ax.bar_label(
            bars,
            fmt="%.1f",
            padding=3,
            fontsize=8,
        )

    ax.set_xticks(positions)
    ax.set_xticklabels(labels)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, 115)
    ax.legend(loc="upper center", ncol=len(series))

    return save_figure(fig, filename)


def extraction_charts(rows):

    order = ["native", "high", "medium", "low"]

    paired = {
        row["quality"]: row
        for row in rows
        if row["scope"] == "paired"
    }

    labels = [quality.title() for quality in order]

    accuracy_path = grouped_chart(
        labels,
        {
            "Exact document": [
                paired[q]["exact_document_accuracy_pct"]
                for q in order
            ],
            "Normalized document": [
                paired[q]["normalized_document_accuracy_pct"]
                for q in order
            ],
            "Numeric fields": [
                paired[q]["numeric_field_accuracy_pct"]
                for q in order
            ],
        },
        "Extraction accuracy — 30 paired documents",
        "Accuracy (%)",
        "extraction_accuracy.png",
    )

    fig, ax = plt.subplots(figsize=(8, 4.5))

    values = [
        paired[q]["p95_latency_ms"]
        for q in order
    ]

    bars = ax.bar(labels, values, color=COLORS)

    ax.set_yscale("log")
    ax.set_ylabel("P95 latency (ms, logarithmic scale)")
    ax.set_title("Extraction latency by document quality")

    ax.bar_label(
        bars,
        labels=[f"{v:,.1f}" for v in values],
        padding=3,
    )

    latency_path = save_figure(
        fig, "extraction_latency.png"
    )

    return [accuracy_path, latency_path]


def matching_chart(rows):

    order = ["EXACT", "FUZZY", "SEMANTIC", "HYBRID"]

    lookup = {
        row["matcher"]: row
        for row in rows
    }

    labels = [
        f"{name}\nUnsafe: {lookup[name]['unsafe_acceptances']}"
        for name in order
    ]

    return grouped_chart(
        labels,
        {
            "Precision": [
                lookup[name]["precision_pct"]
                for name in order
            ],
            "Recall": [
                lookup[name]["recall_pct"]
                for name in order
            ],
            "F1": [
                lookup[name]["f1_pct"]
                for name in order
            ],
        },
        "Product matching — 360 calibrated test cases",
        "Score (%)",
        "matching_comparison.png",
    )


def reconciliation_chart(rows):

    selected = {
        row["strategy"]: row
        for row in rows
        if row["condition"] == "VARIED_DESCRIPTION"
    }

    order = ["EXACT", "FUZZY", "HYBRID"]

    fig, ax = plt.subplots(figsize=(8, 5))

    bottom = np.zeros(len(order))

    for i, (field, label) in enumerate((
        ("challenge_correct", "Correct mapping"),
        ("challenge_reviews", "Manual review"),
        ("challenge_rejections", "Rejected"),
    )):

        values = [
            selected[name][field]
            for name in order
        ]

        bars = ax.bar(
            order,
            values,
            bottom=bottom,
            color=COLORS[i],
            label=label,
        )

        ax.bar_label(
            bars,
            labels=[
                str(value) if value else ""
                for value in values
            ],
            label_type="center",
        )

        bottom += values

    assert all(value == 381 for value in bottom)

    ax.set_title("Reconciliation — varied product descriptions")
    ax.set_ylabel("Challenge items")
    ax.legend()

    return save_figure(
        fig, "reconciliation_challenge.png"
    )


def agent_charts(rows):

    names = {
        "DETERMINISTIC": "Deterministic",
        "FIXED_CONTEXT_LLM": "Fixed-context",
        "TOOL_CALLING_AGENT": "Tool-calling",
    }

    labels = [
        names[row["approach"]]
        for row in rows
    ]

    quality_path = grouped_chart(
        labels,
        {
            "Completion": [
                row["completion_rate"] * 100
                for row in rows
            ],
            "Conditional quality": [
                row["weighted_quality_score"] * 100
                for row in rows
            ],
            "Adjusted quality": [
                row["completion_adjusted_quality_score"] * 100
                for row in rows
            ],
        },
        "Agent investigation — AI-assisted qualitative evaluation",
        "Score (%)",
        "agent_quality.png",
    )

    fig, axes = plt.subplots(
        1, 2, figsize=(11, 4.5)
    )

    latency = [
        row["completed_p95_ms"]
        for row in rows
    ]

    bars = axes[0].bar(
        labels, latency, color=COLORS[:3]
    )

    axes[0].set_yscale("log")
    axes[0].set_title("Completed-report latency")
    axes[0].set_ylabel("P95 latency (ms, log scale)")

    axes[0].bar_label(
        bars,
        labels=[f"{v:,.1f}" for v in latency],
        padding=3,
    )

    costs = [
        row["estimated_cost_usd"]
        for row in rows
    ]

    bars = axes[1].bar(
        labels, costs, color=COLORS[:3]
    )

    axes[1].set_title("Estimated API cost — all 30 cases")
    axes[1].set_ylabel("Estimated cost (USD)")

    axes[1].bar_label(
        bars,
        labels=[f"${value:.4f}" for value in costs],
        padding=3,
    )

    for ax in axes:
        ax.tick_params(axis="x", rotation=15)
        ax.margins(y=0.15)

    fig.tight_layout()

    efficiency_path = save_figure(
        fig, "agent_efficiency.png"
    )

    return [quality_path, efficiency_path]


def markdown_table(headers, rows):

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]

    for row in rows:

        lines.append(
            "| " + " | ".join(map(str, row)) + " |"
        )

    return "\n".join(lines)


def generate_tables(tables):

    sections = [
        "# Day 14 — Benchmark Results",
        "All evaluations use synthetic transactions.",
        "## Document Extraction",
    ]

    sections.append(markdown_table(
        ["Quality", "Scope", "Documents", "Normalized", "Numeric", "P95 (ms)"],
        [
            (
                r["quality"],
                r["scope"],
                r["documents"],
                f"{r['normalized_document_accuracy_pct']:.2f}%",
                f"{r['numeric_field_accuracy_pct']:.2f}%",
                f"{r['p95_latency_ms']:.2f}",
            )
            for r in tables["extraction"]
        ],
    ))

    sections.append("## Product Matching")

    sections.append(markdown_table(
        ["Matcher", "Precision", "Recall", "F1", "Unsafe", "P95 (ms)"],
        [
            (
                r["matcher"],
                f"{r['precision_pct']:.2f}%",
                f"{r['recall_pct']:.2f}%",
                f"{r['f1_pct']:.2f}%",
                r["unsafe_acceptances"],
                f"{r['p95_latency_ms']:.2f}",
            )
            for r in tables["matching"]
        ],
    ))

    sections.append("## Reconciliation Challenge")

    sections.append(markdown_table(
        ["Strategy", "Correct", "Reviews", "Rejected", "Accuracy"],
        [
            (
                r["strategy"],
                r["challenge_correct"],
                r["challenge_reviews"],
                r["challenge_rejections"],
                f"{r['challenge_accuracy'] * 100:.2f}%",
            )
            for r in tables["reconciliation"]
            if r["condition"] == "VARIED_DESCRIPTION"
        ],
    ))

    sections.append("## Agent Investigation")

    sections.append(markdown_table(
        [
            "Approach", "Completed", "Quality",
            "Adjusted Quality", "Critical Cases",
            "P95 (ms)", "Tokens", "Cost (USD)",
        ],
        [
            (
                r["approach"],
                f"{r['completed_investigations']}/27",
                f"{r['weighted_quality_score'] * 100:.2f}%",
                f"{r['completion_adjusted_quality_score'] * 100:.2f}%",
                r["critical_violation_cases"],
                f"{r['completed_p95_ms']:.2f}",
                r["total_tokens"],
                f"{r['estimated_cost_usd']:.4f}",
            )
            for r in tables["agent"]
        ],
    ))

    sections.append(
        "Agent quality scores use AI-assisted rubric assessment, "
        "not independent human evaluation."
    )

    TABLE_PATH.write_text(
        "\n\n".join(sections) + "\n",
        encoding="utf-8",
    )

    print("Generated:", TABLE_PATH.name)


def main():

    original = SOURCE.read_bytes()

    report = json.loads(original)

    assert report["complete"]

    tables = report["component_tables"]

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    configure_style()

    figures = []

    figures.extend(extraction_charts(tables["extraction"]))
    figures.append(matching_chart(tables["matching"]))
    figures.append(reconciliation_chart(tables["reconciliation"]))
    figures.extend(agent_charts(tables["agent"]))

    generate_tables(tables)

    assert len(figures) == 6
    assert all(path.stat().st_size > 0 for path in figures)
    assert SOURCE.read_bytes() == original

    manifest = {
        "complete": True,
        "benchmark_sha256": hashlib.sha256(original).hexdigest(),
        "outputs": [
            {
                "path": path.relative_to(ROOT_DIR).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
            for path in figures + [TABLE_PATH]
        ],
    }

    (SOURCE.parent / "day14_visualization_manifest.json").write_text(
        json.dumps(manifest, indent=4),
        encoding="utf-8",
    )

    print("\nVisualization generation: PASSED")
    print("Figures:", len(figures))
    print("Source integrity: PASSED")


if __name__ == "__main__":
    main()