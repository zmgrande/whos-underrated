"""
charts.py — Plotly figures for the dashboard.

Each function takes a DataFrame that analysis.py already built and returns a
figure. None of them read files, so the dashboard decides what to load and
tests can check figures built from tiny hand-made tables.

    value_scatter(summary, measure)     value vs. sentiment (or attention), gap = distance
                                        from the diagonal, outliers labeled
    gap_leaderboard(summary, n)         the n most underrated and n most overrated
    label_breakdown(summary, ids)       positive / neutral / negative share per player
    player_trend(daily, player_id)      one player's sentiment night by night

Colors have one meaning everywhere: orange = underrated / under-discussed,
aqua = overrated / over-discussed, gray = in between. Comment labels use a
red-gray-blue scale (negative-neutral-positive). Verdicts are always named in
the legend, labels and hover text too, so color never carries meaning alone.
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .settings import SENTIMENT_METRIC, VERDICT_CUTOFF

VERDICT_COLORS = {"underrated": "#f47230", "fair": "#9c9c9c", "overrated": "#00b894"}
ATTENTION_COLORS = {"under-discussed": "#f47230", "normal": "#9c9c9c",
                    "over-discussed": "#00b894"}
LABEL_COLORS = {"negative": "#ec4647", "neutral": "#b8b8b8", "positive": "#257de0"}

INK, INK_2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

# What each measure plots: (gap column, verdict column, colors, y-axis title)
MEASURES = {
    "sentiment": ("sentiment_gap", "verdict", VERDICT_COLORS,
                  "r/nba sentiment (z-score)"),
    "attention": ("attention_gap", "attention_verdict", ATTENTION_COLORS,
                  "How much r/nba talks about him (z-score of log mentions)"),
}


def style(fig: go.Figure, title: str, subtitle: str = "") -> go.Figure:
    """Shared look: system font, recessive grid and axes, compact margins."""
    text = f"{title}<br><sup style='color:{INK_2}'>{subtitle}</sup>" if subtitle else title
    fig.update_layout(
        # Title and subtitle at the very top, legend in its own row under them.
        title={"text": text, "x": 0, "xanchor": "left", "xref": "paper",
               "y": 1, "yref": "container", "yanchor": "top", "pad": {"t": 14},
               "font": {"size": 17}},
        font={"family": FONT, "color": INK, "size": 13},
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        margin={"l": 10, "r": 20, "t": 100, "b": 10},
        hoverlabel={"bgcolor": SURFACE, "font": {"family": FONT, "color": INK}},
        legend={"orientation": "h", "y": 1.01, "yanchor": "bottom", "x": 0,
                "font": {"color": INK_2}, "traceorder": "normal"},
    )
    axis = {"gridcolor": GRID, "linecolor": AXIS, "zerolinecolor": AXIS,
            "automargin": True,          # room for long player names and ticks
            "tickfont": {"color": INK_2}, "title": {"font": {"color": INK_2}}}
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    return fig


# --- Value vs. sentiment -----------------------------------------------------------


def value_scatter(summary: pd.DataFrame, measure: str = "sentiment",
                  n_labels: int = 5, n_headshots: int = 3,
                  show_trend: bool = False) -> go.Figure:
    """x = value_z, y = sentiment_z (or attention). The diagonal is "talked
    about exactly as warmly as his value"; the vertical distance from it is
    the gap. The gray band is the "fair" zone; outside it are the outliers.

    The n_labels most extreme players on each side are named, and the
    n_headshots most extreme get their NBA.com headshot above the dot.
    """
    gap_col, verdict_col, colors, y_title = MEASURES[measure]
    df = summary.assign(y=summary["value_z"] + summary[gap_col])
    fig = go.Figure()

    # The fair band: gap within +-VERDICT_CUTOFF of its own standard deviation.
    lo, hi = df["value_z"].min() - 0.5, df["value_z"].max() + 0.5
    band = VERDICT_CUTOFF * df[gap_col].std() if len(df) > 1 else 0
    fig.add_trace(go.Scatter(
        x=[lo, hi, hi, lo], y=[lo + band, hi + band, hi - band, lo - band],
        mode="lines", fill="toself", fillcolor="rgba(156,156,156,0.12)",
        line={"width": 0},
        hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(
        x=[lo, hi], y=[lo, hi], mode="lines", hoverinfo="skip", showlegend=False,
        line={"color": AXIS, "width": 2, "dash": "dot"}))

    if show_trend and len(df) >= 3:
        slope, intercept = np.polyfit(df["value_z"], df["y"], 1)
        fig.add_trace(go.Scatter(
            x=[lo, hi], y=[slope * lo + intercept, slope * hi + intercept],
            mode="lines", name=f"trend (slope {slope:.2f})",
            line={"color": INK_2, "width": 2, "dash": "dash"}, hoverinfo="skip"))

    for verdict, color in colors.items():
        group = df[df[verdict_col] == verdict]
        fig.add_trace(go.Scatter(
            x=group["value_z"], y=group["y"], mode="markers", name=verdict,
            marker={"size": 11, "color": color, "line": {"color": SURFACE, "width": 2}},
            customdata=group[["full_name", "abbreviation", "mentions", gap_col,
                              "positive", "neutral", "negative"]],
            hovertemplate=(
                "<b>%{customdata[0]}</b> (%{customdata[1]})<br>"
                "value %{x:.2f} · " + measure + " %{y:.2f}<br>"
                "gap %{customdata[3]:+.2f} · %{customdata[2]} mentions<br>"
                "%{customdata[4]} positive · %{customdata[5]} neutral · "
                "%{customdata[6]} negative<extra>" + verdict + "</extra>"),
        ))

    # Name only real outliers (outside the band), the most extreme first.
    middle = list(colors)[1]
    outliers = df[df[verdict_col] != middle]
    extremes = pd.concat([outliers.nsmallest(n_labels, gap_col),
                          outliers.nlargest(n_labels, gap_col)])
    for row in extremes.drop_duplicates("player_id").itertuples():
        fig.add_annotation(x=row.value_z, y=row.y, text=row.full_name, showarrow=False,
                           yshift=-16, font={"size": 11, "color": INK})
    faces = pd.concat([outliers.nsmallest(n_headshots, gap_col),
                       outliers.nlargest(n_headshots, gap_col)]).drop_duplicates("player_id")
    for row in faces.itertuples():
        if isinstance(row.headshot_url, str):
            fig.add_layout_image(source=row.headshot_url, x=row.value_z, y=row.y,
                                 xref="x", yref="y", sizex=0.6, sizey=0.6,
                                 xanchor="center", yanchor="bottom", layer="above")

    fig.update_xaxes(title="On-court value: total_value (z-score)", range=[lo, hi])
    fig.update_yaxes(title=y_title)
    return style(fig, f"Who's underrated? Value vs. {measure}",
                 "Below the dotted line: r/nba is colder than his value. "
                 "Gray band: within the normal range.")


# --- Leaderboard -------------------------------------------------------------------


def gap_leaderboard(summary: pd.DataFrame, n: int = 10,
                    measure: str = "sentiment") -> go.Figure:
    """Horizontal bars of the gap: the n most negative (underrated) at the
    top, the n most positive (overrated) at the bottom."""
    gap_col, verdict_col, colors, _ = MEASURES[measure]
    top = pd.concat([summary.nsmallest(n, gap_col), summary.nlargest(n, gap_col)])
    top = top.drop_duplicates("player_id").sort_values(gap_col, ascending=False)
    fig = go.Figure()
    for verdict, color in colors.items():          # one trace each, for the legend
        group = top[top[verdict_col] == verdict]
        fig.add_trace(go.Bar(
            x=group[gap_col], y=group["full_name"], orientation="h", name=verdict,
            marker={"color": color, "line": {"color": SURFACE, "width": 2}},
            customdata=group[["abbreviation", "mentions"]],
            hovertemplate=("<b>%{y}</b> (%{customdata[0]})<br>gap %{x:+.2f} · "
                           "%{customdata[1]} mentions<extra>" + verdict + "</extra>"),
        ))
    fig.update_layout(barcornerradius=4, height=max(320, 26 * len(top) + 140))
    # Keep the sorted order across traces (plotly draws the first category at
    # the bottom, so the most underrated ends up on top).
    fig.update_yaxes(categoryorder="array", categoryarray=list(top["full_name"]))
    fig.update_xaxes(title=f"{measure} gap (z-score difference): "
                           "← underrated · overrated →", zeroline=True)
    fig.update_yaxes(title=None)
    return style(fig, f"Biggest {measure} gaps",
                 "Gap = sentiment z-score minus value z-score")


# --- Label mix ---------------------------------------------------------------------


def label_breakdown(summary: pd.DataFrame, player_ids=None, n: int = 12) -> go.Figure:
    """100% stacked bars: the share of each player's mentions the model called
    negative, neutral and positive. Default: the n most-mentioned players."""
    df = (summary[summary["player_id"].isin(player_ids)] if player_ids is not None
          else summary.nlargest(n, "mentions"))
    df = df.sort_values("mentions")
    fig = go.Figure()
    for label in ["negative", "neutral", "positive"]:
        share = df[label] / df["mentions"] * 100
        fig.add_trace(go.Bar(
            x=share, y=df["full_name"], orientation="h", name=label,
            marker={"color": LABEL_COLORS[label], "line": {"color": SURFACE, "width": 2}},
            customdata=df[[label, "mentions"]],
            hovertemplate=("<b>%{y}</b><br>" + label + ": %{customdata[0]} of "
                           "%{customdata[1]} mentions (%{x:.0f}%)<extra></extra>"),
        ))
    fig.update_layout(barmode="stack", height=max(260, 28 * len(df) + 120))
    fig.update_xaxes(title="Share of sampled mentions (%)", range=[0, 100])
    fig.update_yaxes(title=None)
    return style(fig, "What the comments said",
                 "Each mention labeled by the sentiment model")


# --- One player over time ----------------------------------------------------------


def player_trend(daily: pd.DataFrame, player_id: int, window: int = 5,
                 metric: str = SENTIMENT_METRIC) -> go.Figure:
    """Each night's sentiment as a dot (bigger = more mentions) and a rolling
    average over his last `window` nights with mentions. Nights without
    mentions have no dot: no data, not zero."""
    df = daily[(daily["player_id"] == player_id) & daily[metric].notna()]
    df = df.sort_values("game_date")
    name = df["full_name"].iloc[0] if len(df) else "this player"
    fig = go.Figure()
    fig.add_hline(y=0, line={"color": AXIS, "width": 1})
    fig.add_trace(go.Scatter(
        x=df["game_date"], y=df[metric], mode="markers", name="one night",
        marker={"size": 8 + 2 * np.sqrt(df["mentions"]), "color": "#257de0",
                "opacity": 0.55, "line": {"color": SURFACE, "width": 2}},
        customdata=df[["mentions", "positive", "neutral", "negative"]],
        hovertemplate=("%{x}<br>sentiment %{y:+.2f} · %{customdata[0]} mentions<br>"
                       "%{customdata[1]} positive · %{customdata[2]} neutral · "
                       "%{customdata[3]} negative<extra></extra>"),
    ))
    fig.add_trace(go.Scatter(
        x=df["game_date"], y=df[metric].rolling(window, min_periods=1).mean(),
        mode="lines", name=f"{window}-night average",
        line={"color": "#1757ac", "width": 2}, hoverinfo="skip",
    ))
    fig.update_yaxes(title="Sentiment (−1 negative … +1 positive)", range=[-1.05, 1.05])
    dates = pd.to_datetime(df["game_date"])
    if len(dates):           # pad the range so one or two nights don't zoom to hours
        fig.update_xaxes(range=[dates.min() - pd.Timedelta(days=3),
                                dates.max() + pd.Timedelta(days=3)])
    fig.update_xaxes(title=None, type="date", tickformat="%b %d")
    nights = f"{len(df)} night{'s' if len(df) != 1 else ''} with mentions"
    return style(fig, f"{name}: sentiment night by night", nights)
