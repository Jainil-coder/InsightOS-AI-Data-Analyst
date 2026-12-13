import pandas as pd
import plotly.express as px
import streamlit as st

def render_dashboard(df: pd.DataFrame, key_prefix="insightos_dash"):
    """Render a generic dashboard and return the filtered DataFrame."""
    if df is None or df.empty:
        st.info("Upload a non-empty dataset to build a dashboard.")
        return pd.DataFrame()

    st.subheader("Interactive Dashboard")
    numeric = df.select_dtypes(include="number").columns.tolist()
    categorical = df.select_dtypes(include=["object", "category", "bool"]).columns.tolist()
    for col in df.columns:
        if col not in categorical and df[col].nunique(dropna=True) <= 30:
            categorical.append(col)

    filtered = df.copy()
    with st.expander("Filters", expanded=True):
        cols = st.columns(2)
        for i, col in enumerate(categorical[:6]):
            values = df[col].dropna().unique().tolist()
            if 1 < len(values) <= 100:
                selected = cols[i % 2].multiselect(
                    f"{col}", sorted(values, key=str), key=f"{key_prefix}_{col}"
                )
                if selected:
                    filtered = filtered[filtered[col].isin(selected)]

        if numeric:
            metric_filter = st.selectbox("Numeric range filter", ["None"] + numeric,
                                         key=f"{key_prefix}_filter")
            if metric_filter != "None":
                s = pd.to_numeric(df[metric_filter], errors="coerce").dropna()
                if not s.empty and s.min() < s.max():
                    lo, hi = st.slider(metric_filter, float(s.min()), float(s.max()),
                                       (float(s.min()), float(s.max())),
                                       key=f"{key_prefix}_range")
                    filtered = filtered[pd.to_numeric(filtered[metric_filter],
                                                       errors="coerce").between(lo, hi)]

    st.caption(f"Showing {len(filtered):,} of {len(df):,} rows")
    m = st.columns(4)
    m[0].metric("Rows", f"{len(filtered):,}")
    m[1].metric("Columns", f"{filtered.shape[1]:,}")
    m[2].metric("Missing cells", f"{int(filtered.isna().sum().sum()):,}")
    m[3].metric("Duplicate rows", f"{int(filtered.duplicated().sum()):,}")

    if numeric and not filtered.empty:
        value_col = st.selectbox("Numeric metric", numeric, key=f"{key_prefix}_metric")
        vals = pd.to_numeric(filtered[value_col], errors="coerce").dropna()
        if not vals.empty:
            k = st.columns(4)
            k[0].metric("Mean", f"{vals.mean():,.2f}")
            k[1].metric("Median", f"{vals.median():,.2f}")
            k[2].metric("Minimum", f"{vals.min():,.2f}")
            k[3].metric("Maximum", f"{vals.max():,.2f}")
        st.plotly_chart(px.histogram(filtered, x=value_col, nbins=30,
                                     marginal="box", title=f"Distribution of {value_col}"),
                        use_container_width=True)

    if len(numeric) >= 2 and not filtered.empty:
        st.markdown("#### Relationship analysis")
        a, b = st.columns(2)
        x = a.selectbox("X-axis", numeric, key=f"{key_prefix}_x")
        y = b.selectbox("Y-axis", numeric, index=1, key=f"{key_prefix}_y")
        color = st.selectbox("Color grouping", ["None"] + categorical,
                             key=f"{key_prefix}_color")
        fig = px.scatter(filtered, x=x, y=y,
                         color=None if color == "None" else color,
                         title=f"{y} vs. {x}")
        st.plotly_chart(fig, use_container_width=True)

    if categorical and numeric and not filtered.empty:
        st.markdown("#### Category comparison")
        c = st.selectbox("Category", categorical, key=f"{key_prefix}_cat")
        v = st.selectbox("Value", numeric, key=f"{key_prefix}_val")
        grouped = (filtered.groupby(c, dropna=False)[v].mean()
                   .sort_values(ascending=False).head(20).reset_index())
        st.plotly_chart(px.bar(grouped, x=c, y=v,
                               title=f"Average {v} by {c} (top 20)"),
                        use_container_width=True)

    with st.expander("Filtered data preview"):
        st.dataframe(filtered.head(500), use_container_width=True)
    return filtered
