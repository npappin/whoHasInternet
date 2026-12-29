#!/usr/bin/env python3

import bdcdata, pathlib, us, tqdm

bdcdata.load_dotenv()

for state in tqdm.tqdm(us.STATES_AND_TERRITORIES):
    print(state.abbr)
    df = bdcdata.availability.fixed(
        state=state.abbr, technology="all", release="latest", cache=False, progress=True
    )
    df = df.rename(
        columns={
            "max_advertised_download_speed": "max_down",
            "max_advertised_upload_speed": "max_up",
            "business_residential_code": "biz_res_code",
        },
    )
    df["throughput"] = df.max_down + df.max_up
    fastestOfferings = df.sort_values(by="throughput", ascending=False).drop_duplicates(
        subset="location_id", keep="first"
    )
    fastestOfferings["county_geoid"] = fastestOfferings.block_geoid.str[0:5]
    fastestOfferings = fastestOfferings.drop(
        columns=["frn", "provider_id", "biz_res_code", "block_geoid", "h3_res8_id"]
    )
    subset = fastestOfferings[
        [
            "brand_name",
            "technology",
            "max_down",
            "max_up",
            "low_latency",
            "county_geoid",
        ]
    ]
    subset = subset.value_counts().reset_index()
    subset.to_parquet(path=pathlib.Path('data', f"{state.abbr}.parquet"))
