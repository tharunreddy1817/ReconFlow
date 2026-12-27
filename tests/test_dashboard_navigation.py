import pytest
import streamlit as st

from dashboard import navigation
from dashboard.navigation import (
    navigate_to_human_review,
    navigate_to_investigation_details,
    apply_pending_navigation,
)



@pytest.fixture
def state(monkeypatch):

    session_state = {}

    monkeypatch.setattr(
        navigation.st,
        "session_state",
        session_state,
    )

    return session_state


def test_request_navigation(state):

    navigation.request_navigation(
        "Investigations",
        investigation_invoice_id="INV-001",
    )

    assert state["pending_navigation"] == {
        "view": "Investigations",

        "context": {
            "investigation_invoice_id": "INV-001",
        },
    }

    assert "active_view" not in state


def test_invalid_navigation_view(state):

    with pytest.raises(ValueError):

        navigation.request_navigation(
            "Unknown view"
        )

    assert "pending_navigation" not in state


def test_apply_pending_navigation(state):

    navigation.request_navigation(
        "Investigations",
        investigation_invoice_id="INV-001",
    )

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Investigations"

    assert (
        state["investigation_invoice_id"]
        == "INV-001"
    )

    assert "pending_navigation" not in state


def test_no_pending_navigation(state):

    state["active_view"] = "Overview"

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Overview"


def test_navigate_to_investigation(state):

    state["last_investigation_result"] = {
        "invoice_id": "OLD-INVOICE"
    }

    navigation.navigate_to_investigation(
        "INV-00275"
    )

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Investigations"

    assert (
        state["investigation_workspace"]
        == "New investigation"
    )

    assert (
        state["investigation_invoice_id"]
        == "INV-00275"
    )

    assert (
        state["investigation_navigation_invoice_id"]
        == "INV-00275"
    )

    assert state["last_investigation_result"] is None


def test_navigate_to_invoice_history(state):

    state["invoice_investigation_history_offset"] = 50

    state["selected_invoice_investigation_id"] = (
        "old-investigation"
    )

    navigation.navigate_to_invoice_investigations(
        "INV-00275"
    )

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Investigations"

    assert (
        state["investigation_workspace"]
        == "Invoice investigations"
    )

    assert (
        state["invoice_investigation_invoice_id"]
        == "INV-00275"
    )

    assert (
        state["invoice_history_navigation_invoice_id"]
        == "INV-00275"
    )

    assert (
        state["invoice_investigation_history_offset"]
        == 0
    )

    assert (
        state["selected_invoice_investigation_id"]
        is None
    )


def test_navigate_to_human_review(state):

    navigation.navigate_to_human_review(
        "investigation-001"
    )

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Human Review"

    assert (
        state["selected_investigation_id"]
        == "investigation-001"
    )

    assert (
        state["review_navigation_investigation_id"]
        == "investigation-001"
    )


def test_navigation_is_consumed_once(state):

    navigation.navigate_to_investigation(
        "INV-001"
    )

    navigation.apply_pending_navigation()

    state["active_view"] = "Overview"

    navigation.apply_pending_navigation()

    assert state["active_view"] == "Overview"

def test_navigate_to_pending_review():

    investigation_id = "investigation-001"

    navigate_to_human_review(
        investigation_id,
        "PENDING",
    )

    apply_pending_navigation()

    assert st.session_state["active_view"] == "Human Review"

    assert (
        st.session_state["review_workspace"]
        == "Pending reviews"
    )

    assert (
        st.session_state["review_navigation_investigation_id"]
        == investigation_id
    )

    assert st.session_state["pending_review_offset"] == 0

    assert st.session_state["selected_pending_review_id"] is None

    assert st.session_state["investigation_detail_navigation_id"] is None

@pytest.mark.parametrize(
    "review_status",
    ["APPROVED", "REJECTED"],
)
def test_navigate_to_review_history(review_status):

    investigation_id = "investigation-001"

    navigate_to_human_review(
        investigation_id,
        review_status,
    )

    apply_pending_navigation()

    assert st.session_state["active_view"] == "Human Review"

    assert (
        st.session_state["review_workspace"]
        == "Review history"
    )

    assert (
        st.session_state["review_history_filter"]
        == review_status
    )

    assert (
        st.session_state["review_navigation_investigation_id"]
        == investigation_id
    )

    assert st.session_state["review_history_offset"] == 0

    assert st.session_state["selected_review_history_id"] is None

def test_navigate_back_to_investigation():

    investigation_id = "investigation-001"

    navigate_to_investigation_details(
        investigation_id
    )

    apply_pending_navigation()

    assert st.session_state["active_view"] == "Investigations"

    assert (
        st.session_state["investigation_workspace"]
        == "Investigation history"
    )

    assert (
        st.session_state["investigation_detail_navigation_id"]
        == investigation_id
    )

    assert (
        st.session_state["selected_investigation_id"]
        == investigation_id
    )

    assert st.session_state["review_navigation_investigation_id"] is None

@pytest.mark.parametrize(
    "review_status",
    [
        "FAILED",
        "COMPLETED",
        "UNKNOWN",
        "",
        None,
    ],
)
def test_invalid_review_navigation_status(review_status):

    with pytest.raises(
        ValueError,
        match="Invalid review navigation status",
    ):

        navigate_to_human_review(
            "investigation-001",
            review_status,
        )

def test_review_navigation_is_deferred():

    st.session_state["active_view"] = "Investigations"

    navigate_to_human_review(
        "investigation-001",
        "PENDING",
    )

    assert (
        st.session_state["active_view"]
        == "Investigations"
    )

    apply_pending_navigation()

    assert (
        st.session_state["active_view"]
        == "Human Review"
    )

    assert st.session_state.get("pending_navigation") is None

