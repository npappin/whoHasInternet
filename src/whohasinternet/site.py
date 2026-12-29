"""Streamlit site: map fixed internet by speed and technology, by county.

Run from the project root with:
    uv run streamlit run src/whohasinternet/site.py
"""

import json
import math
import pathlib
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pydeck as pdk  # type: ignore
import streamlit as st
import us

DATA = pathlib.Path(__file__).parents[2] / "data"
ALL_STATES = "All states"

# FCC technology codes, with whether each starts out checked.
TECHNOLOGIES = {
    50: ("Fiber", True),
    40: ("Cable", True),
    10: ("Copper / DSL", True),
    71: ("Licensed fixed wireless", True),
    70: ("Unlicensed fixed wireless", True),
    72: ("Licensed-by-rule fixed wireless", True),
    61: ("Low-orbit satellite (Starlink)", False),
    60: ("Geostationary satellite", False),
    0: ("Other", False),
}

# A speed gets a slider stop if it is the best offer at this share of all locations.
# Lower it for more stops: the data has over 200 distinct speeds, most very rare.
MIN_STOP_SHARE = 0.001

# Goals as (download, upload) in Mbps. Each gets a button that sets both sliders,
# and its speeds are always slider stops, however common they are.
GOALS = [(100, 20), (150, 150), (250, 50), (500, 500)]

# One-hue ramp, light to dark. Reversed on dark backgrounds so that low values
# recede into the page in both themes.
RAMP = [
    "#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced",
    "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e",
]  # fmt: skip


@st.cache_data
def load_offers() -> pd.DataFrame:
    """One row per county and fastest offering, with a count of locations."""
    files = sorted(DATA.glob("*.parquet"))
    if not files:
        return pd.DataFrame()
    offers = pd.concat(
        [pd.read_parquet(f).assign(state=f.stem) for f in files], ignore_index=True
    )
    offers = offers.rename(columns={"count": "locations", "county_geoid": "geoid"})
    return offers


@st.cache_data
def load_shapes() -> dict[str, dict[str, Any]]:
    collection = json.loads((DATA / "geo" / "counties.json").read_text())
    return {f["properties"]["geoid"]: f for f in collection["features"]}


def summarize_counties(offers: pd.DataFrame, matching: pd.DataFrame) -> pd.DataFrame:
    """Total and matching locations per county. Counties with no match stay, at 0."""
    counties = offers.groupby("geoid").agg(
        state=("state", "first"), locations=("locations", "sum")
    )
    found = matching.groupby("geoid").locations.sum()
    counties["matching"] = found.reindex(counties.index, fill_value=0).astype(int)
    counties["share"] = 100 * counties.matching / counties.locations
    shapes = load_shapes()
    counties.insert(0, "county", [shapes[g]["properties"]["county"] for g in counties.index])
    return counties


def ramp() -> list[str]:
    return RAMP[::-1] if st.context.theme.type == "dark" else RAMP


def flat_points(coordinates: list[Any]) -> Iterator[list[float]]:
    if isinstance(coordinates[0], (int, float)):
        yield coordinates
    else:
        for part in coordinates:
            yield from flat_points(part)


def view_for(state: str, features: list[dict[str, Any]]) -> pdk.ViewState:
    if state == ALL_STATES:
        return pdk.ViewState(latitude=38.5, longitude=-96, zoom=2.7)
    points = [p for f in features for p in flat_points(f["geometry"]["coordinates"])]
    lons, lats = zip(*points)
    if max(lons) - min(lons) > 180:  # Alaska crosses the antimeridian
        lons = [lon - 360 if lon > 0 else lon for lon in lons]
    # Fit the state's box, in Web Mercator degrees, into the map's usual pixel size.
    top, bottom = (
        math.degrees(math.asinh(math.tan(math.radians(lat)))) for lat in (max(lats), min(lats))
    )
    width, height = max(max(lons) - min(lons), 0.05), max(top - bottom, 0.05)
    middle = math.radians((top + bottom) / 2)
    return pdk.ViewState(
        latitude=math.degrees(math.atan(math.sinh(middle))),
        longitude=(max(lons) + min(lons)) / 2,
        zoom=math.log2(360 / 512 * min(540 / width, 470 / height)),
    )


def county_map(counties: pd.DataFrame, state: str) -> str | None:
    """Draw the map and return the geoid of the clicked county, if any."""
    colors, shapes = ramp(), load_shapes()
    features: list[dict[str, Any]] = []
    for row in counties.reset_index().to_dict("records"):
        share: float = row["share"]
        color = colors[round(share / 100 * (len(colors) - 1))]
        features.append(
            {
                "type": "Feature",
                "geometry": shapes[row["geoid"]]["geometry"],
                "properties": {
                    "geoid": row["geoid"],
                    "name": f"{row['county']}, {row['state']}",
                    "share": f"{share:.1f}%",
                    "matching": f"{row['matching']:,}",
                    "locations": f"{row['locations']:,}",
                    "fill": [int(color[i : i + 2], 16) for i in (1, 3, 5)] + [215],
                },
            }
        )
    layer = pdk.Layer(
        "GeoJsonLayer",
        id="counties",
        data={"type": "FeatureCollection", "features": features},
        get_fill_color="properties.fill",
        get_line_color=[128, 128, 128, 110],
        line_width_min_pixels=0.5,
        pickable=True,
        auto_highlight=True,
    )
    key = f"map-{state}"  # a new state starts with nothing selected
    st.pydeck_chart(
        pdk.Deck(
            # None follows the Streamlit theme. pydeck's type hints are wrong for this
            # and for tooltip, which also takes a dict.
            map_style=None,  # pyright: ignore[reportArgumentType]
            initial_view_state=view_for(state, features),
            layers=[layer],
            tooltip={  # pyright: ignore[reportArgumentType]
                "html": "<b>{name}</b><br>{share} match<br>{matching} of {locations} locations"
            },
        ),
        height=520,
        on_select="rerun",
        key=key,
        alt=f"County map of {state}, shaded by the share of locations that match",
    )
    st.html(
        '<div style="display:flex;align-items:center;gap:.6rem;font-size:.85rem">'
        "<span>0%</span>"
        f'<div style="width:220px;height:10px;border-radius:4px;'
        f'background:linear-gradient(to right,{",".join(colors)})"></div>'
        "<span>100% of locations match</span></div>"
    )
    # Read the click from session state: Pylance can't type st.pydeck_chart's result.
    event: Any = st.session_state[key]
    picked = event.selection.objects.get("counties")
    return str(picked[0]["properties"]["geoid"]) if picked else None


@st.cache_data
def common_speeds(column: str) -> list[int]:
    """Common speeds in the national data, so stops stay put when the state changes."""
    offers = load_offers()
    share = offers.groupby(column).locations.sum() / offers.locations.sum()
    common = share.index[share >= MIN_STOP_SHARE]
    return [int(speed) for speed in common]


def speed_slider(label: str, column: str, key: str, goal_speeds: list[int]) -> int:
    return st.select_slider(
        label,
        sorted({0, *goal_speeds, *common_speeds(column)}),
        format_func=lambda mbps: f"{mbps:,} Mbps" if mbps else "Any",
        key=key,
    )


def set_goal(down: int, up: int) -> None:
    st.session_state.down = down
    st.session_state.up = up


def controls() -> tuple[int, int, list[int]]:
    """Sidebar filters: minimum download, minimum upload, technology codes."""
    with st.sidebar:
        st.header("Speed")
        st.caption("Goals, download/upload in Mbps")
        with st.container(horizontal=True):
            for goal in GOALS:
                st.button(
                    f"{goal[0]:,}/{goal[1]:,}",
                    key=f"goal-{goal[0]}-{goal[1]}",
                    on_click=set_goal,
                    args=goal,
                )
        down = speed_slider("Minimum download", "max_down", "down", [d for d, _ in GOALS])
        up = speed_slider("Minimum upload", "max_up", "up", [u for _, u in GOALS])
        st.header("Technology")
        techs = [
            code
            for code, (label, checked) in TECHNOLOGIES.items()
            if st.checkbox(label, value=checked, key=f"tech-{code}")
        ]
    return down, up, techs


def main() -> None:
    st.set_page_config(page_title="Who has internet?", page_icon="📡", layout="wide")
    st.title("Who has internet?")

    st.markdown(
        "Have you ever wondered what the broadband map would look like with different definitions of what is the internet?"
    )
    
    st.markdown(
        "This is a tool that allows you to define your own definitions and see how it changes the map. "
        "Drag the sliders to the left and select your own definition of broadband and see how it changes the map. "
    )
    
    offers = load_offers()
    if offers.empty:
        st.error("No data found. Run `src/whohasinternet/builder.py` from the project root first.")
        st.stop()

    down, up, techs = controls()
    names = {s.abbr: s.name for s in us.STATES_AND_TERRITORIES}

    def state_name(abbr: str) -> str:
        return names.get(abbr, abbr)

    states = sorted(offers.state.unique(), key=state_name)
    state = st.selectbox(
        "State",
        [ALL_STATES, *states],
        format_func=state_name,
        key="state",
        bind="query-params",  # deep links, named after the key: ?state=...
    )
    if state != ALL_STATES:
        offers = offers[offers.state == state]

    matching = offers[
        (offers.max_down >= down) & (offers.max_up >= up) & offers.technology.isin(techs)
    ]
    counties = summarize_counties(offers, matching)

    st.caption(
        f"Share of locations whose fastest offer is at least {down:,} Mbps down and "
        f"{up:,} Mbps up, on a checked technology."
    )
    if not techs:
        st.warning("No technology is checked, so nothing matches.")
    map_side, card_side = st.columns([2, 1], gap="medium")
    with map_side:
        geoid = county_map(counties, state)

    if geoid is not None and geoid in counties.index:
        matching = matching[matching.geoid == geoid]
        total = counties.locations[geoid]
        place = f"{counties.county[geoid]}, {counties.state[geoid]}"
        hint = "Click the county again to clear it."
    else:
        geoid = None
        total = counties.locations.sum()
        place = "United States" if state == ALL_STATES else state_name(state)
        hint = "Click a county on the map for its details."

    found = matching.locations.sum()
    with card_side:
        st.header(place)
        st.caption(hint)
        st.metric("Locations that match", f"{found / total:.1%}", border=True)
        st.metric("Matching locations", f"{found:,}", border=True)
        st.metric("All locations", f"{total:,}", border=True)

    count = st.column_config.NumberColumn
    if geoid is None:
        st.subheader("Counties")
        # Streamlit's signature mentions pyarrow, which has no type hints.
        st.dataframe(  # pyright: ignore[reportUnknownMemberType]
            counties.sort_values("share", ascending=False),
            hide_index=True,
            column_order=["county", "state", "share", "matching", "locations"],
            column_config={
                "county": "County",
                "state": "State",
                "share": count("Share that match", format="%.1f%%"),
                "matching": count("Matching locations", format="localized"),
                "locations": count("All locations", format="localized"),
            },
        )

    st.subheader("Providers of the matching offers")
    providers = matching.groupby("brand_name").locations.sum().sort_values(ascending=False)
    # Streamlit's signature mentions pyarrow, which has no type hints.
    st.dataframe(  # pyright: ignore[reportUnknownMemberType]
        providers.reset_index(),
        hide_index=True,
        column_config={
            "brand_name": "Provider",
            "locations": count("Matching locations", format="localized"),
        },
    )

    with st.expander("How to read this data"):
        st.markdown(
            """
- Each location is counted once, under its **fastest offer** (download plus upload).
  Slower options at the same address are not in this data. A home with both fiber and
  cable usually counts only as fiber, so checking only cable leaves it out.
- These are **advertised** speeds that providers report to the FCC, not measured speeds
  or subscriptions.
- Residential and business offers are combined.
"""
        )


main()
