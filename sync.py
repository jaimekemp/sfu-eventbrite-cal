import os
import json
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from icalendar import Calendar, Event

ORGANIZER_URL = "https://www.eventbrite.ca/o/sfu-continuing-studies-114281492581"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-CA,en;q=0.9",
}

response = requests.get(ORGANIZER_URL, headers=HEADERS, timeout=20)
response.raise_for_status()

soup = BeautifulSoup(response.text, "html.parser")
cal = Calendar()
cal.add("prodid", "-//SFU Continuing Studies//Eventbrite Sync//EN")
cal.add("version", "2.0")
cal.add("x-wr-calname", "SFU Continuing Studies Events")
cal.add("x-wr-timezone", "America/Vancouver")

seen_urls = set()

for script in soup.find_all("script", type="application/ld+json"):
    try:
        data = json.loads(script.string)
    except (TypeError, json.JSONDecodeError):
        continue

    items = data if isinstance(data, list) else [data]
    for item in items:
        if item.get("@type") != "Event":
            continue

        event_url = item.get("url", "").split("?")[0]
        if not event_url or event_url in seen_urls:
            continue
        seen_urls.add(event_url)

        event = Event()
        event.add("uid", f"{event_url.split('-')[-1]}@sfu-eventbrite.ca")
        event.add("summary", item.get("name", "SFU Continuing Studies Event"))

        description = item.get("description", "").strip()
        event.add("description", f"{description}\n\nRegister on Eventbrite: {event_url}")
        event.add("url", event_url)

        if item.get("startDate"):
            start_dt = datetime.fromisoformat(item["startDate"])
            event.add("dtstart", start_dt)
            if item.get("endDate"):
                event.add("dtend", datetime.fromisoformat(item["endDate"]))
            else:
                event.add("dtend", start_dt + timedelta(hours=1))

        location = item.get("location", {})
        if isinstance(location, dict):
            if location.get("@type") == "VirtualLocation":
                event.add("location", "Online")
            else:
                venue_name = location.get("name", "")
                address = location.get("address", {})
                street = address.get("streetAddress", "") if isinstance(address, dict) else ""
                locality = address.get("addressLocality", "") if isinstance(address, dict) else ""
                full_loc = ", ".join(filter(None, [venue_name, street, locality]))
                if full_loc:
                    event.add("location", full_loc)

        cal.add_component(event)

os.makedirs("public", exist_ok=True)
with open("public/sfu-events.ics", "wb") as f:
    f.write(cal.to_ical())

print(f"Exported {len(seen_urls)} events to public/sfu-events.ics")
