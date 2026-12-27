from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class Metric:

    label: str

    value: str | int | float

    help: str | None = None


def render_metrics(
    metrics: list[Metric],
    columns: int = 4,
) -> None:

    if columns < 1:

        raise ValueError(
            "Columns must be positive"
        )

    if not metrics:
        return

    for start in range(
        0,
        len(metrics),
        columns,
    ):

        batch = metrics[
            start:start + columns
        ]

        containers = st.columns(
            len(batch)
        )

        for container, metric in zip(
            containers,
            batch,
        ):

            with container:

                st.metric(
                    label=metric.label,
                    value=metric.value,
                    help=metric.help,
                )