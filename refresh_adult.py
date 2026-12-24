"""Read-only, branch-scoped public appointment feed; no patient records."""
import json
from datetime import datetime, timezone
from pathlib import Path
from refresh import MOSCOW, paged, normalize, earliest

ADULT = {
    "lisovskaya": "Лисовская Александра Александровна",
    "leshchenko": "Лещенко Мария Викторовна",
    "nikitchuk": "Никитчук Мария Игоревна",
    "smorodinov": "Смородинов Дмитрий Валерьевич",
    "titova": "Титова Сабина Асарийятовна",
    "molchanova": "Молчанова Татьяна Владимировна",
    "erohina": ("Ерохина Дарья Владимировна", "Третьякова Дарья Владимировна", "Ерохина (Третьякова) Дарья Владимировна"),
    "stahanova": ("Стаханова Мария Михайловна", "Жевлакова Мария Михайловна", "Стаханова (Жевлакова) Мария Михайловна"),
    "ryabceva": "Рябцева Ирина Викторовна",
    "udina": "Юдина Елена Юрьевна",
    "kochegarov": "Кочегаров Виктор Егорович",
    "korobkova": "Коробкова Лариса Николаевна",
    "novikova": "Новикова Олеся Евгеньевна",
    "gorushkov": "Горюшков Константин Георгиевич",
    "rombonen": "Ромбонен Ирина Владиславовна",
    "son": "Сон Сергей Десебович",
    "vaulin": "Ваулин Юрий Николаевич",
    "yasacov": "Ясаков Фируз Хайруллоевич",
    "bagrecova": "Багрецова Елена Анатольевна",
    "trofimov": "Трофимов Максим Валерьевич",
    "andronik": "Андроник Денис Игоревич",
    "tomayly": "Томайлы Мария Евгеньевна",
    "dmitrieva": "Дмитриева Екатерина Александровна",
    "vnukova": "Внукова Кристина Игоревна",
    "sturua": "Стуруа Михеил Михайлович",
    "svobodnaya": "Свободная Ксения Витальевна",
    "sakovich": "Сакович Ольга Николаевна",
}
CNS = {
    "klimovskaya": "Климовская Регина Рафаилевна",
    "ronzhina": "Ронжина Ольга Сергеевна",
    "shipilova": "Шипилова Валерия Валериевна",
    "zaharchenko": "Захарченко Юлия Сергеевна",
    "kan": "Кан Дарья Сергеевна",
    "kudrina": "Кудрина Елена Александровна",
    "lebedeva": "Лебедева Ольга Артуровна",
    "koryakina": "Корякина Алина Вадимовна",
    "menshikova": "Меньшикова Юлия Леонидовна",
    "bagrecova": ADULT["bagrecova"],
    "trofimov": ADULT["trofimov"],
    "hondkaryan": "Хондкарян Нелли Кареновна",
    "litaeva": "Литаева Мария Павловна",
}

def branch_type(branch):
    name = normalize(branch.get("name", "")).replace("m+", "м+")
    address = normalize(branch.get("address", ""))
    if "ленинградская" not in address or "98" not in address:
        return None
    if "м+клиник" not in name or "дети" in name:
        return None
    return "cns" if "цнс" in name else "adult"

def slots_for(branch, roster, pilot, now):
    lid, town = branch["id"], branch["town_id"]
    doctors = list(paged("/models/doctor/all/", detailed="false", lpu_ids=lid))
    matched = {}
    for slug, names in roster.items():
        names = names if isinstance(names, tuple) else (names,)
        candidates = [d for d in doctors if normalize(d.get("efio")) in {normalize(n) for n in names} and str(lid) in map(str, d.get("lpus", []))]
        if len(candidates) == 1:
            matched[slug] = candidates[0]["id"]
    if pilot not in matched or len(set(map(str, matched.values()))) != len(matched):
        raise RuntimeError("Could not uniquely verify doctor identity")
    rows = list(paged("/schedule/", town_id=town, doctor_ids=",".join(map(str, matched.values())), lpu_ids=lid, date_start=now.date().isoformat(), days=30))
    slots = {slug: earliest(rows, matched[slug], lid, now) if slug in matched else None for slug in roster}
    print("Branch verified; matched:", len(matched), "available:", sum(v is not None for v in slots.values()))
    print("Unmatched public profile slugs:", ", ".join(s for s in roster if s not in matched) or "none")
    return slots

def main():
    now = datetime.now(MOSCOW)
    branches = list(paged("/models/lpu/", has_doctors_with_schedule="true"))
    selected = {}
    for key in ("adult", "cns"):
        candidates = [b for b in branches if branch_type(b) == key]
        if len(candidates) != 1:
            print("Cannot uniquely verify branch:", key)
            raise RuntimeError("Branch identity is ambiguous")
        selected[key] = candidates[0]
    if selected["adult"]["id"] == selected["cns"]["id"]:
        raise RuntimeError("Branches must be distinct")
    adult = slots_for(selected["adult"], ADULT, "lisovskaya", now)
    cns = slots_for(selected["cns"], CNS, "kan", now)
    updated = datetime.now(timezone.utc).isoformat()
    for name, slots in (("adult", adult), ("cns", cns)):
        Path(name + ".json").write_text(json.dumps({"schema": 1, "updated_at": updated, "slots": slots}, ensure_ascii=False) + chr(10), encoding="utf-8")

if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Availability refresh failed:", type(error).__name__)
        raise SystemExit(1)
