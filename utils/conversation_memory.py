"""
Session-based conversational memory for InsightOS.

Only a bounded number of recent turns are retained in Streamlit session_state.
No conversation history is written to disk or shared between user sessions.
"""

from collections import deque

import pandas as pd
import streamlit as st


CONVERSATION_KEY = "insightos_conversation"
DATASET_KEY = "insightos_memory_dataset_signature"
MAX_MESSAGES = 16
MAX_CONTEXT_CHARS = 10000
MAX_RESULT_ROWS = 8


def initialize_conversation(dataset_signature):
    """Initialize memory and reset it when the uploaded dataset changes."""
    previous_signature = st.session_state.get(DATASET_KEY)

    if previous_signature != dataset_signature:
        st.session_state[DATASET_KEY] = dataset_signature
        st.session_state[CONVERSATION_KEY] = []


def get_conversation():
    """Return the current session's conversation."""
    return st.session_state.get(CONVERSATION_KEY, [])


def clear_conversation(dataset_signature=None):
    """Clear messages while retaining the current dataset association."""
    st.session_state[CONVERSATION_KEY] = []
    if dataset_signature is not None:
        st.session_state[DATASET_KEY] = dataset_signature


def add_user_message(content):
    """Append a user message and keep the memory bounded."""
    messages = list(get_conversation())
    messages.append({
        "role": "user",
        "content": str(content).strip()
    })
    st.session_state[CONVERSATION_KEY] = messages[-MAX_MESSAGES:]


def _bounded_result(result):
    """Keep session memory lightweight while retaining useful result context."""
    if isinstance(result, pd.DataFrame):
        return result.iloc[:50, :12].copy()
    if isinstance(result, pd.Series):
        return result.iloc[:50].copy()
    if isinstance(result, dict):
        return dict(list(result.items())[:30])
    if isinstance(result, (str, int, float, bool)) or result is None:
        return str(result)[:3000] if isinstance(result, str) else result
    return str(result)[:3000]


def add_assistant_message(content, results=None, reasoning_summary=""):
    """Store the assistant answer and bounded computed outputs for follow-ups."""
    messages = list(get_conversation())
    compact_results = []
    for item in (results or [])[:8]:
        compact_results.append({
            "title": str(item.get("title", "Analysis result"))[:200],
            "operation": str(item.get("operation", ""))[:100],
            "result": _bounded_result(item.get("result"))
        })

    messages.append({
        "role": "assistant",
        "content": str(content or "")[:5000],
        "results": compact_results,
        "reasoning_summary": str(reasoning_summary or "")[:1000]
    })
    st.session_state[CONVERSATION_KEY] = messages[-MAX_MESSAGES:]


def _compact_result(result):
    """Convert prior computed outputs into a concise text context."""
    if isinstance(result, pd.DataFrame):
        if result.empty:
            return "Empty table."
        return result.head(MAX_RESULT_ROWS).to_string(max_rows=MAX_RESULT_ROWS)
    if isinstance(result, pd.Series):
        return result.head(MAX_RESULT_ROWS).to_string()
    if isinstance(result, dict):
        parts = []
        for key, value in list(result.items())[:20]:
            parts.append("{}: {}".format(key, value))
        return "; ".join(parts)
    return str(result)


def _message_context(message):
    """Format one prior turn, including a small excerpt of calculated results."""
    role = "User" if message.get("role") == "user" else "InsightOS"
    content = str(message.get("content", ""))[:1800]
    chunks = ["{}: {}".format(role, content)]

    if message.get("role") == "assistant":
        for item in message.get("results", [])[:5]:
            title = item.get("title", "Computed result")
            result_text = _compact_result(item.get("result"))
            chunks.append(
                "Previously computed — {}: {}".format(title, result_text[:1200])
            )

    return "\n".join(chunks)


def build_contextual_question(current_question, dataframe):
    """
    Create a self-contained request for the existing analysis planner.

    The dataset itself is not copied into the prompt. The existing planner still
    receives the real DataFrame as its second argument and executes calculations
    locally through the existing analysis engine.
    """
    history = get_conversation()[:-1]  # Exclude the just-added current user message.
    recent_history = history[-10:]

    if not recent_history:
        return current_question

    context_blocks = [_message_context(message) for message in recent_history]
    context_text = "\n\n".join(context_blocks)
    context_text = context_text[-MAX_CONTEXT_CHARS:]

    columns = ", ".join(str(column) for column in dataframe.columns.tolist())
    return (
        "You are answering a follow-up question in an ongoing data-analysis "
        "conversation. Use the prior conversation to resolve references such as "
        "'it', 'that make', 'the same comparison', 'those results', and omitted "
        "filters. The current uploaded dataset is authoritative. Use only columns "
        "that exist in this dataset. Recalculate any requested values from the "
        "current DataFrame; do not treat earlier assistant text as a substitute "
        "for computation. If the current question changes a filter or comparison, "
        "apply the new condition while preserving relevant earlier context. "
        "If a reference cannot be resolved confidently, ask for clarification "
        "rather than guessing.\n\n"
        "AVAILABLE DATASET COLUMNS:\n{}\n\n"
        "RECENT CONVERSATION:\n{}\n\n"
        "CURRENT USER QUESTION:\n{}\n\n"
        "Translate the current question into a clear, standalone analytical "
        "request for the existing analysis planner. Preserve the user's intent "
        "and any relevant previous entity, metric, grouping, or filter."
    ).format(columns, context_text, current_question)
