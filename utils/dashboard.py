import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st


def _date_columns(df):
    found = []
    for col in df.columns:
        s = df[col]
        if pd.api.types.is_datetime64_any_dtype(s):
            found.append(col)
        elif pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            sample = s.dropna().astype(str).head(200)
            if len(sample) >= 3 and pd.to_datetime(sample, errors="coerce").notna().mean() >= 0.8:
                found.append(col)
    return found


def _apply_filters(df):
    filtered = df.copy()
    candidates = []
    for col in df.columns:
        s = df[col]
        categorical = (pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)
                       or isinstance(s.dtype, pd.CategoricalDtype) or pd.api.types.is_bool_dtype(s))
        if categorical and 1 < s.nunique(dropna=True) <= 50:
            candidates.append(col)

    if not candidates:
        st.info("No categorical columns with 2–50 distinct values were found for filtering.")
        return filtered

    st.markdown("#### Filter your dataset")
    cols = st.columns(min(3, len(candidates)))
    for i, col in enumerate(candidates):
        options = sorted(df[col].dropna().astype(str).unique().tolist(), key=str.lower)
        with cols[i % len(cols)]:
            selected = st.multiselect("Filter by {}".format(col), options, default=options,
                                      key="dashboard_filter_{}".format(i))
            include_missing = st.checkbox("Include missing values", value=True,
                                           key="dashboard_missing_{}".format(i))
        mask = df[col].astype("string").isin(selected)
        if include_missing:
            mask = mask | df[col].isna()
        filtered = filtered.loc[mask]
    return filtered


def _render_kpis(df):
    numeric = df.select_dtypes(include=np.number).columns.tolist()
    metrics = st.columns(4)
    metrics[0].metric("Rows", "{:,}".format(len(df)))
    metrics[1].metric("Columns", "{:,}".format(len(df.columns)))
    metrics[2].metric("Missing Cells", "{:,}".format(int(df.isna().sum().sum())))
    metrics[3].metric("Duplicate Rows", "{:,}".format(int(df.duplicated().sum())))

    if numeric:
        st.markdown("#### Numeric Snapshot")
        field = st.selectbox("Choose a numeric field for a quick summary", numeric,
                             key="dashboard_kpi_numeric")
        values = pd.to_numeric(df[field], errors="coerce").dropna()
        if not values.empty:
            cards = st.columns(3)
            cards[0].metric("Average {}".format(field), "{:,.2f}".format(values.mean()))
            cards[1].metric("Median {}".format(field), "{:,.2f}".format(values.median()))
            cards[2].metric("Total {}".format(field), "{:,.2f}".format(values.sum()))


def _render_chart(df):
    numeric = df.select_dtypes(include=np.number).columns.tolist()
    dates = _date_columns(df)
    categorical = [c for c in df.columns if c not in numeric and c not in dates
                   and df[c].nunique(dropna=True) <= 100]

    st.markdown("#### Build a chart")
    chart_type = st.selectbox("Chart type", ["Bar", "Line", "Scatter", "Histogram", "Box", "Pie"],
                              key="dashboard_chart_type")

    if chart_type == "Histogram":
        if not numeric:
            st.info("A histogram requires a numeric column.")
            return
        x = st.selectbox("Numeric column", numeric, key="dashboard_hist_x")
        fig = px.histogram(df, x=x, title="Distribution of {}".format(x), marginal="box")

    elif chart_type == "Scatter":
        if len(numeric) < 2:
            st.info("A scatter plot requires at least two numeric columns.")
            return
        c1, c2, c3 = st.columns(3)
        with c1:
            x = st.selectbox("X-axis", numeric, key="dashboard_scatter_x")
        with c2:
            y = st.selectbox("Y-axis", [c for c in numeric if c != x], key="dashboard_scatter_y")
        with c3:
            color = st.selectbox("Color by (optional)", ["None"] + categorical,
                                 key="dashboard_scatter_color")
        fig = px.scatter(df, x=x, y=y, color=None if color == "None" else color,
                         title="{} vs {}".format(y, x))

    elif chart_type == "Pie":
        if not categorical:
            st.info("A pie chart requires a categorical column.")
            return
        category = st.selectbox("Category", categorical, key="dashboard_pie_category")
        counts = (df[category].fillna("Missing").astype(str).value_counts().head(10)
                  .rename_axis(category).reset_index(name="Count"))
        fig = px.pie(counts, names=category, values="Count",
                     title="Top 10 values in {}".format(category), hole=0.35)

    elif chart_type == "Line":
        x_options = dates + categorical + numeric
        if not x_options or not numeric:
            st.info("A line chart requires an X-axis field and a numeric field.")
            return
        c1, c2 = st.columns(2)
        with c1:
            x = st.selectbox("X-axis", x_options, key="dashboard_line_x")
        with c2:
            y = st.selectbox("Y-axis", numeric, key="dashboard_line_y")
        agg = st.selectbox("Aggregation", ["Mean", "Sum"], key="dashboard_line_agg")
        data = df[[x, y]].copy()
        if x in dates:
            data[x] = pd.to_datetime(data[x], errors="coerce")
        data[y] = pd.to_numeric(data[y], errors="coerce")
        data = data.dropna()
        if data.empty:
            st.info("No valid values are available for this line chart.")
            return
        data = data.groupby(x, as_index=False)[y].mean() if agg == "Mean" else data.groupby(x, as_index=False)[y].sum()
        data = data.sort_values(x)
        fig = px.line(data, x=x, y=y, markers=True, title="{} by {}".format(agg, x))

    else:  # Bar or Box
        if not numeric:
            st.info("{} charts require a numeric column.".format(chart_type))
            return
        x_options = categorical + dates
        if chart_type == "Box" and not x_options:
            y = st.selectbox("Numeric column", numeric, key="dashboard_box_y")
            fig = px.box(df, y=y, title="Distribution of {}".format(y))
        elif not x_options:
            st.info("A bar chart requires a categorical or date column.")
            return
        else:
            c1, c2 = st.columns(2)
            with c1:
                x = st.selectbox("Group by", x_options, key="dashboard_{}_x".format(chart_type.lower()))
            with c2:
                y = st.selectbox("Numeric value", numeric, key="dashboard_{}_y".format(chart_type.lower()))
            data = df[[x, y]].copy()
            if x in dates:
                data[x] = pd.to_datetime(data[x], errors="coerce")
            data[y] = pd.to_numeric(data[y], errors="coerce")
            data = data.dropna(subset=[x])
            if chart_type == "Bar":
                agg = st.selectbox("Aggregation", ["Mean", "Sum", "Count"], key="dashboard_bar_agg")
                if agg == "Count":
                    data = data.groupby(x, as_index=False)[y].count().rename(columns={y: "Count"})
                    y_value = "Count"
                else:
                    data = data.dropna(subset=[y])
                    data = data.groupby(x, as_index=False)[y].mean() if agg == "Mean" else data.groupby(x, as_index=False)[y].sum()
                    y_value = y
                data = data.sort_values(y_value, ascending=False).head(30)
                fig = px.bar(data, x=x, y=y_value, title="{} by {}".format(agg, x))
            else:
                data = data.dropna(subset=[y])
                if data.empty:
                    st.info("No valid values are available for this box plot.")
                    return
                fig = px.box(data, x=x, y=y, title="{} distribution by {}".format(y, x))

    fig.update_layout(template="plotly_white", height=500,
                      margin=dict(l=20, r=20, t=60, b=20))
    st.plotly_chart(fig, use_container_width=True)


def render_dashboard(df):
    """Render the InsightOS dashboard without modifying the original dataframe."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        st.info("Upload a non-empty dataset to build an interactive dashboard.")
        return

    st.subheader("Interactive Dashboard")
    st.write("Explore your dataset using dynamic filters, summary metrics, and interactive charts.")
    filtered = _apply_filters(df)
    if filtered.empty:
        st.warning("No rows match the selected filters. Adjust the filters to continue.")
        return

    st.caption("Showing {:,} of {:,} rows after filtering.".format(len(filtered), len(df)))
    _render_kpis(filtered)
    st.divider()
    _render_chart(filtered)
