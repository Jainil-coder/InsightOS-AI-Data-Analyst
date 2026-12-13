import hashlib
import pandas as pd
import streamlit as st

def _fingerprint(df):
    sample = df.head(25).to_csv(index=False).encode("utf-8", errors="replace")
    schema = "|".join(f"{c}:{t}" for c, t in zip(df.columns, df.dtypes))
    return hashlib.sha256(f"{df.shape}|{schema}|".encode() + sample).hexdigest()

def initialize_conversation(df, max_history=12):
    fingerprint = _fingerprint(df)
    if st.session_state.get("insightos_dataset_fingerprint") != fingerprint:
        st.session_state["insightos_dataset_fingerprint"] = fingerprint
        st.session_state["insightos_messages"] = []
    st.session_state.setdefault("insightos_messages", [])
    st.session_state["insightos_max_history"] = max_history

def get_history():
    return st.session_state.get("insightos_messages", [])

def add_message(role, content):
    if role not in ("user", "assistant"):
        raise ValueError("role must be user or assistant")
    messages = get_history() + [{"role": role, "content": str(content)}]
    st.session_state["insightos_messages"] = messages[-int(
        st.session_state.get("insightos_max_history", 12)):]

def clear_conversation():
    st.session_state["insightos_messages"] = []

def render_chat(df, answer_fn, title="Ask follow-up questions"):
    """
    answer_fn(question, dataframe, recent_history) -> answer string.
    Connect this callback to the Gemini function already used by your app.
    """
    initialize_conversation(df)
    st.subheader(title)
    st.caption("History lasts for this session and resets when the dataset changes.")
    if st.button("Clear chat", key="insightos_clear_chat"):
        clear_conversation()
        st.rerun()

    for item in get_history():
        with st.chat_message(item["role"]):
            st.markdown(item["content"])

    question = st.chat_input("Ask a follow-up about your dataset...")
    if question:
        add_message("user", question)
        with st.chat_message("user"):
            st.markdown(question)
        history = get_history()[:-1]
        with st.chat_message("assistant"):
            with st.spinner("Analyzing follow-up..."):
                try:
                    answer = answer_fn(question, df, history)
                    answer = str(answer or "I couldn't generate an answer.")
                except Exception as exc:
                    answer = f"Analysis could not be completed: {exc}"
            st.markdown(answer)
        add_message("assistant", answer)
