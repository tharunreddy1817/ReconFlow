import streamlit as st


def change_page(
    state_key: str,
    offset: int,
) -> None:

    st.session_state[state_key] = max(
        0,
        offset,
    )


def render_pagination(
    *,
    total: int,
    returned: int,
    limit: int,
    offset: int,
    state_key: str,
    key_prefix: str,
) -> None:

    if returned > 0:

        st.caption(
            f"Showing {offset + 1}–"
            f"{offset + returned} "
            f"of {total:,} records"
        )

    else:

        st.caption(
            f"No records on this page. "
            f"Total records: {total:,}"
        )

    previous, next_page = st.columns(2)

    with previous:

        st.button(
            "Previous",
            key=f"{key_prefix}_previous",
            disabled=offset == 0,
            on_click=change_page,
            args=(
                state_key,
                offset - limit,
            ),
        )

    with next_page:

        st.button(
            "Next",
            key=f"{key_prefix}_next",
            disabled=offset + limit >= total,
            on_click=change_page,
            args=(
                state_key,
                offset + limit,
            ),
        )

    if returned == 0 and offset > 0:

        st.button(
            "Return to first page",
            key=f"{key_prefix}_reset",
            on_click=change_page,
            args=(state_key, 0),
        )