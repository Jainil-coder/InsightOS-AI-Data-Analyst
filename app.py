import hashlib
import re

import streamlit as st
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns

from utils.analysis_engine import (
    get_dataset_metadata,
    get_eda_summary,
    create_plan,
    execute_task
)
from utils.insight_generator import generate_insights
from utils.dashboard import render_dashboard
from utils.report_generator import create_pdf_report
from utils.conversation_memory import (
    initialize_conversation,
    build_contextual_question,
    add_user_message,
    add_assistant_message,
    get_conversation,
    clear_conversation
)


st.set_page_config(
    page_title="InsightOS: AI Data Analyst",
    page_icon="📊",
    layout="wide"
)

st.title("InsightOS")
st.write(
    "Upload your dataset and interact with it. "
    "Ask questions, explore follow-ups, and receive evidence-based insights."
)


def display_analysis_result(result, fig=None):
    """Render supported result types consistently."""
    if fig is not None:
        st.pyplot(fig, use_container_width=True)
        plt.close(fig)
        return

    if isinstance(result, pd.DataFrame):
        st.dataframe(result, use_container_width=True)
    elif isinstance(result, pd.Series):
        st.dataframe(result.to_frame(), use_container_width=True)
    elif isinstance(result, dict):
        st.json(result)
    else:
        st.write(result)


def safe_filename(filename):
    """Create a filesystem-safe PDF filename."""
    stem = re.sub(
        r"[^A-Za-z0-9_-]+",
        "_",
        filename.rsplit(".", 1)[0]
    ).strip("_")
    return (stem or "insightos_dataset") + "_analysis_report.pdf"


def dataset_signature(uploaded_file, dataframe):
    """Identify the uploaded dataset so chat memory never leaks across files."""
    digest = hashlib.sha256(uploaded_file.getvalue()).hexdigest()
    return "{}:{}:{}".format(uploaded_file.name, len(dataframe), digest)


uploaded = st.file_uploader("Upload your CSV file", type=["csv"])

if uploaded is not None:
    try:
        uploaded.seek(0)
        df = pd.read_csv(uploaded)

        if df.empty or len(df.columns) == 0:
            st.error("The uploaded CSV contains no usable data.")
            st.stop()

        if not df.columns.is_unique:
            st.error("Duplicate column names are not supported.")
            st.stop()

        # A new dataset starts a new session conversation and invalidates its PDF.
        current_signature = dataset_signature(uploaded, df)
        initialize_conversation(current_signature)

        st.session_state["insightos_upload_signature"] = current_signature
        if st.session_state.get("insightos_pdf_signature") != current_signature:
            st.session_state.pop("insightos_pdf_bytes", None)
            st.session_state.pop("insightos_pdf_filename", None)
            st.session_state["insightos_pdf_signature"] = current_signature

        st.subheader("Dataset Preview")
        st.dataframe(df.head(10), use_container_width=True)

        col1, col2, col3 = st.columns(3)
        col1.metric("Total Rows", "{:,}".format(len(df)))
        col2.metric("Total Columns", len(df.columns))
        col3.metric("Duplicate Rows", "{:,}".format(df.duplicated().sum()))

        # Phase 2: Interactive dashboard.
        with st.expander("Interactive Dashboard", expanded=True):
            render_dashboard(df)

        # Existing automatic EDA remains available.
        with st.expander("Automatic Exploratory Data Analysis"):
            st.subheader("Dataset Information")
            st.json(get_dataset_metadata(df))

            get_eda_summary(df)

            st.subheader("Numerical Statistics")
            numeric_cols = df.select_dtypes(include=np.number).columns.tolist()
            if numeric_cols:
                useful_stats = (
                    df[numeric_cols]
                    .describe()
                    .T[["count", "mean", "std", "min", "25%", "50%", "75%", "max"]]
                    .round(2)
                )
                st.dataframe(useful_stats, use_container_width=True)
            else:
                st.info("No numerical columns found.")

            st.subheader("Missing Values")
            missing = df.isna().sum()
            st.dataframe(missing.rename("Missing Count"), use_container_width=True)

            missing_nonzero = missing[missing > 0]
            if not missing_nonzero.empty:
                fig, ax = plt.subplots(figsize=(10, 4))
                sns.barplot(
                    x=missing_nonzero.index.astype(str),
                    y=missing_nonzero.values,
                    ax=ax
                )
                ax.set_title("Missing Values by Column")
                ax.set_ylabel("Missing Count")
                ax.tick_params(axis="x", rotation=45)
                fig.tight_layout()
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)
            else:
                st.success("No missing values found.")

            st.subheader("Correlation Heatmap")
            if len(numeric_cols) >= 2:
                fig, ax = plt.subplots(figsize=(10, 6))
                sns.heatmap(
                    df[numeric_cols].corr(),
                    annot=True,
                    fmt=".2f",
                    cmap="coolwarm",
                    center=0,
                    ax=ax
                )
                ax.set_title("Feature Correlation")
                fig.tight_layout()
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)
            else:
                st.info(
                    "At least two numerical columns are required "
                    "to generate a correlation heatmap."
                )

            st.subheader("Numerical Distributions")
            for column in numeric_cols[:8]:
                values = pd.to_numeric(df[column], errors="coerce").dropna()
                if values.empty:
                    continue
                fig, ax = plt.subplots(figsize=(8, 3))
                sns.histplot(values, kde=True, ax=ax)
                ax.set_title("Distribution of {}".format(column))
                fig.tight_layout()
                st.pyplot(fig, use_container_width=True)
                plt.close(fig)

        # Phase 4: render the current session's conversation.
        st.divider()
        st.subheader("Ask Your Data Analyst")
        st.caption(
            "InsightOS remembers this conversation while your session is active. "
            "Upload a different CSV or clear the chat to start fresh."
        )

        if st.button("Clear Conversation", key="clear_insightos_chat"):
            clear_conversation(current_signature)
            st.session_state.pop("insightos_pdf_bytes", None)
            st.session_state.pop("insightos_pdf_filename", None)
            st.rerun()

        for message in get_conversation():
            with st.chat_message(message["role"]):
                if message["role"] == "user":
                    st.markdown(message["content"])
                else:
                    if message.get("reasoning_summary"):
                        st.caption("Analysis approach: " + message["reasoning_summary"])

                    for item in message.get("results", []):
                        st.markdown("**{}**".format(item.get("title", "Analysis result")))
                        display_analysis_result(item.get("result"))

                    if message.get("content"):
                        st.markdown(message["content"])

        question = st.chat_input(
            "Ask a question or follow up on your previous analysis..."
        )

        if question:
            add_user_message(question)

            # The planner receives the current question plus a bounded,
            # readable summary of recent conversation turns.
            contextual_question = build_contextual_question(
                current_question=question,
                dataframe=df
            )

            with st.chat_message("user"):
                st.markdown(question)

            with st.chat_message("assistant"):
                try:
                    with st.spinner("InsightOS is understanding your question..."):
                        plan = create_plan(contextual_question, df)

                    reasoning = plan.get("reasoning_summary", "")
                    st.caption("Analysis approach: " + str(reasoning))

                    with st.expander("View Generated Analysis Plan"):
                        st.json(plan)

                    results = []
                    successful_tasks = 0
                    failed_tasks = 0

                    for index, task in enumerate(
                        plan.get("analysis_tasks", []),
                        start=1
                    ):
                        st.markdown(
                            "### {}. {}".format(index, task.get("title", "Analysis"))
                        )

                        try:
                            with st.spinner(
                                "Executing {}...".format(task.get("operation", "analysis"))
                            ):
                                result, fig = execute_task(df, task)

                            successful_tasks += 1
                            display_analysis_result(result, fig)

                            results.append({
                                "title": task.get("title", "Analysis result"),
                                "operation": task.get("operation", ""),
                                "result": result
                            })

                        except Exception as task_error:
                            failed_tasks += 1
                            st.warning(
                                "Could not execute this task: {}".format(task_error)
                            )

                    if successful_tasks == 0:
                        st.error("No analytical tasks could be completed.")
                    else:
                        with st.spinner(
                            "InsightOS is preparing evidence-based insights..."
                        ):
                            insights = generate_insights(
                                question=contextual_question,
                                results=results
                            )

                        st.markdown(insights)

                        add_assistant_message(
                            content=insights,
                            results=results,
                            reasoning_summary=reasoning
                        )

                        # Generate a fresh report for the latest completed question.
                        try:
                            with st.spinner("Generating your downloadable PDF report..."):
                                pdf_bytes = create_pdf_report(
                                    df=df,
                                    dataset_name=uploaded.name,
                                    question=question,
                                    results=results,
                                    insights=insights
                                )

                            st.session_state["insightos_pdf_bytes"] = pdf_bytes
                            st.session_state["insightos_pdf_filename"] = safe_filename(
                                uploaded.name
                            )
                            st.session_state["insightos_pdf_signature"] = current_signature
                            st.success("Your updated PDF report is ready to download.")
                        except Exception as report_error:
                            st.warning(
                                "Analysis completed, but PDF generation failed: {}".format(
                                    report_error
                                )
                            )

                        status = "Completed {} analytical task(s).".format(
                            successful_tasks
                        )
                        if failed_tasks:
                            status += " {} task(s) could not be completed.".format(
                                failed_tasks
                            )
                        st.success(status)

                except Exception as exc:
                    st.error("Analysis failed: {}".format(exc))

        # PDF download remains available across Streamlit reruns.
        if st.session_state.get("insightos_pdf_bytes"):
            st.divider()
            st.subheader("Download Your Analysis Report")
            st.write(
                "The PDF contains the dataset profile, data-quality assessment, "
                "analysis results, and generated insights for the latest question."
            )
            st.download_button(
                label="Download PDF Report",
                data=st.session_state["insightos_pdf_bytes"],
                file_name=st.session_state.get(
                    "insightos_pdf_filename",
                    "InsightOS_analysis_report.pdf"
                ),
                mime="application/pdf",
                type="primary",
                key="insightos_download_pdf"
            )

    except Exception as exc:
        st.error("Could not process the uploaded CSV: {}".format(exc))
else:
    st.info("Upload a CSV file to begin analyzing your data.")

