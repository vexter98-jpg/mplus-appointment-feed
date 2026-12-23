import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

BASE = "https://api.medflex.ru"
MOSCOW = ZoneInfo("Europe/Moscow")
NAME = "Попова Марина Юрьевна"

def normalize(value):
    return re.sub(r"[^a-zа-яё0-9+]", "", str(value).lower().replace("ё", "е"))

def request(path, query):
    token = os.environ.get("MEDFLEX_TOKEN")
    if not token:
        raise RuntimeError("MedFlex secret is not configured")
    headers = {"Authorization": "Token " + token, "Accept": "application/json"}
    with urlopen(Request(BASE + path + "?" + urlencode(query), headers=headers), timeout=30) as resp:
        return json.load(resp)

def records(data):
    if not isinstance(data, list):
        raise ValueError("Unexpected API response")
    for item in data:
        if isinstance(item, list):
            yield from records(item)
        elif isinstance(item, dict):
            yield item
        else:
            raise ValueError("Unexpected API data item")

def paged(path, **query):
    page = 1
    while page <= 20:
        result = request(path, {**query, "page": page})
        yield from records(result["data"])
        count = int(result.get("num_pages", page))
        if page >= count:
            return
        page += 1
    raise RuntimeError("Too many result pages")

def is_child_branch(branch):
    return (normalize(branch.get("name", "")).find("клиникдети") >= 0
            and "областная" in normalize(branch.get("address", ""))
            and re.search(r"(?<![0-9])7(?![0-9])", str(branch.get("address",""))) is not None)

def earliest(rows, did, lid, now):
    dates = []
    for row in rows:
        if str(row.get("doctor_id")) != str(did) or str(row.get("lpu_id")) != str(lid):
            continue
        for cell in row.get("cells", []):
            value = str(cell.get("dt_start", ""))
            dt = datetime.fromisoformat(value)
            dt = dt.replace(tzinfo=MOSCOW) if dt.tzinfo is None else dt.astimezone(MOSCOW)
            if dt > now:
                dates.append(dt)
    return min(dates).isoformat() if dates else None

def main():
    now = datetime.now(MOSCOW)
    branches = [branch for branch in paged("/models/lpu/", has_doctors_with_schedule="true")
                if is_child_branch(branch)]
    if len(branches) != 1:
        raise RuntimeError("Could not uniquely verify the children clinic branch")
    branch = branches[0]
    lid, town = branch["id"], branch["town_id"]
    doctor = [d for d in paged("/models/doctor/all/", detailed="false", lpu_ids=lid)
              if normalize(d.get("efio")) == normalize(NAME) and str(lid) in map(str, d.get("lpus",[]))]
    if len(doctor) != 1:
        raise RuntimeError("Could not uniquely verify the doctor and branch")
    did = doctor[0]["id"]
    slots = paged("/schedule/", town_id=town, doctor_ids=did, lpu_ids=lid,
                  date_start=now.date().isoformat(), days=30)
    slot = earliest(slots, did, lid, now)
    payload = {"schema": 1, "updated_at": datetime.now(timezone.utc).isoformat(), "slot": slot}
    Path("popova.json").write_text(json.dumps(payload, ensure_ascii=False) + chr(10), encoding="utf-8")
    print("Availability feed updated; slot available:", bool(slot))

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Read-only availability refresh failed:", type(error).__name__)
        raise SystemExit(1)
