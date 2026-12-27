from typing import Any

import streamlit as st


def render_evidence_references(
    references: list[dict[str, Any]],
) -> None:

    if not references:

        st.caption("No evidence references available.")

        return

    for index, reference in enumerate(
        references,
        start=1,
    ):

        with st.container(border=True):

            st.write(f"**Evidence {index}**")

            st.text(
                "Tool call ID: "
                f"{reference['call_id']}"
            )

            st.text(
                reference["description"]
            )