"""Unauthenticated public search probes only. Never read credentials or book."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import httpx


def main():
    start = date.today() + timedelta(days=14)
    end = start + timedelta(days=2)
    search = "https://serpapi.com/search.json"
    shared = dict(currency="GBP", adults=2)
    tests = [
        (
            "Hotels",
            search,
            dict(
                params=dict(
                    shared,
                    engine="google_hotels",
                    q="Paris",
                    check_in_date=str(start),
                    check_out_date=str(end),
                )
            ),
        ),
        (
            "Flights",
            search,
            dict(
                params=dict(
                    shared,
                    engine="google_flights",
                    departure_id="LHR",
                    arrival_id="CDG",
                    outbound_date=str(start),
                    return_date=str(end),
                )
            ),
        ),
        (
            "LiteAPI",
            "https://api.liteapi.travel/v3.0/hotels/rates",
            dict(
                json=dict(
                    cityName="Paris",
                    countryCode="FR",
                    currency="GBP",
                    guestNationality="GB",
                    occupancies=[dict(adults=2)],
                    checkin=str(start),
                    checkout=str(end),
                )
            ),
        ),
        (
            "Duffel",
            "https://api.duffel.com/air/offer_requests",
            dict(
                headers={"Duffel-Version": "v2"},
                json=dict(
                    data=dict(
                        slices=[
                            dict(
                                origin="LHR",
                                destination="CDG",
                                departure_date=str(start),
                            )
                        ],
                        passengers=[dict(type="adult")] * 2,
                    )
                ),
            ),
        ),
        (
            "Amadeus",
            "https://test.api.amadeus.com/v2/shopping/flight-offers",
            dict(
                params=dict(
                    originLocationCode="LHR",
                    destinationLocationCode="CDG",
                    departureDate=str(start),
                    returnDate=str(end),
                    adults=2,
                )
            ),
        ),
        (
            "Booking sandbox",
            "https://demandapi-sandbox.booking.com/3.1/accommodations/search",
            dict(
                json=dict(
                    checkin=str(start),
                    checkout=str(end),
                    country="fr",
                    guests=dict(number_of_adults=2, number_of_rooms=1),
                )
            ),
        ),
    ]
    rows = []
    import sys

    for name, url, kwargs in tests:
        if "--flight-only" in sys.argv and name != "Flights":
            continue
        row = dict(
            name=name,
            url=url,
            start=str(start),
            end=str(end),
            utc=datetime.now(timezone.utc).isoformat(),
        )
        try:
            r = httpx.request(
                "POST" if "json" in kwargs else "GET",
                url,
                timeout=10,
                follow_redirects=False,
                **kwargs,
            )
            row.update(status=r.status_code, content_type=r.headers.get("content-type"))
            if "json" in (row["content_type"] or ""):
                data = r.json()
                row["keys"] = list(data)[:15] if isinstance(data, dict) else []
                if r.is_success and name == "Flights":
                    meta = data.get("search_metadata", {})
                    row["metadata"] = {
                        k: meta.get(k) for k in ("status", "created_at", "processed_at")
                    }
                    row["parameters"] = {
                        k: data.get("search_parameters", {}).get(k)
                        for k in kwargs["params"]
                    }
                    row["offers"] = [
                        dict(
                            price=f.get("price"),
                            dates=[
                                leg.get("departure_airport", {}).get("time")
                                for leg in f.get("flights", [])
                            ],
                        )
                        for f in data.get("best_flights", [])[:3]
                    ]
                if r.is_error and isinstance(data, dict):
                    row["error"] = str(
                        data.get("errors")
                        or data.get("error")
                        or data.get("message")
                        or ""
                    )[:170]
        except (httpx.HTTPError, ValueError) as e:
            row["failure"] = type(e).__name__
        rows.append(row)
        print(name, row.get("status"), row.get("error", row.get("failure", "")))
    path = Path(__file__).with_name(".local")
    path.mkdir(exist_ok=True)
    (
        path
        / ("flight-check.json" if "--flight-only" in sys.argv else "offer-probes.json")
    ).write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
