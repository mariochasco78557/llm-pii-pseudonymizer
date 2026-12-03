"""Seeded generator for the synthetic golden set.

Everything here is fictional. Names are combined at random from small pools,
identifiers are random numbers with valid (or deliberately broken) checksums,
emails use the reserved ``example.*`` domains (RFC 2606). Any resemblance to a
real person, phone or account is coincidental.

Usage::

    python golden/generate.py            # rewrite golden/*.jsonl and roster.csv
    python golden/generate.py --check    # exit 1 if the committed files differ

Templates use placeholders, and the renderer records the exact span of each one:

* ``{S.full}``, ``{S.short}``, ``{S.inv}``, ``{S.lower}``, ``{S.upper}``: roster
  person in role slot ``S`` (also ``S2``, ``G``, ``G2``, ``T``), typed by role.
* ``{S.first}``, ``{S.surnames}``, ``{S.s1}``: partial mentions, typed ``PERSON``.
* ``{S=literal text}``: a full mention written exactly as given.
* ``{S~literal text}``: a partial mention (``PERSON``) written exactly as given.
* ``{X.full}``, ``{X.first}``, ``{X.s1}``: a person who is *not* on the roster.
* ``{phone}``, ``{email}``, ``{dni}``, ``{iban}``...: structured values.
* ``{TYPE:literal}``: a structured literal, e.g. ``{EMAIL:tavren.a@example.org}``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from templates import ADVERSARIAL, CHALLENGE, CHATS, EMAILS, INJECTION, MINUTES

HERE = Path(__file__).resolve().parent
SEED = 20261203
DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"

# --- roster ---------------------------------------------------------------------------------

CORE = [
    # person_id, role, given_names, surname1, surname2, aliases
    ("s01", "student", "Tavren", "Quillo", "Velañeda", ""),
    ("s02", "student", "Marisel", "Quillo", "Velañeda", ""),
    ("s03", "student", "Blanca", "Doveta", "Valquist", ""),
    ("s04", "student", "Ivolen Sarvel", "Brastel-Ovano", "Ternavo", ""),
    ("s05", "student", "Brenor Calbin", "Ostrel de Valquira", "Zarvendi", ""),
    ("s06", "student", "Jarvel Ostrin", "Marvecho", "Tolvarés", "Jarvo"),
    ("s07", "student", "Lúvena", "Lustrano", "Peñaverd", ""),
    ("s08", "student", "Fenrow", "Korvedi", "Nobradel", ""),
    ("s09", "student", "Kessira", "Hostarel", "Quiradel", ""),
    ("s10", "student", "Pellan", "Ravondi", "Sastrevi", ""),
    ("g01", "guardian", "Dovessa", "Velañeda", "Pelvaro", ""),
    ("g02", "guardian", "Galvane", "Quillo", "Jalmeta", ""),
    ("g03", "guardian", "Hestra", "Valquist", "Galdabri", ""),
    ("g04", "guardian", "Quorin", "Brastel-Ovano", "Ulvaré", ""),
    ("g05", "guardian", "Mivaleña", "Zarvendi", "Torvalde", ""),
    ("t01", "staff", "Ravesa", "Hostarel", "Castevir", ""),
    ("t02", "staff", "Tolvine", "Ferrovel", "Olmavet", ""),
    ("t03", "staff", "Ulrena", "Irvasen", "Dolmaré", ""),
]
# Every name below is invented from syllables; none is a common name or surname in Spain.
YOUTH = [
    "Abrelo",
    "Belvane",
    "Cendrix",
    "Dalvero",
    "Esmorel",
    "Falquin",
    "Gorvane",
    "Helvio",
    "Isarel",
    "Jolvar",
    "Kavrine",
    "Lirvane",
    "Malvesa",
    "Nolvar",
    "Ostavio",
    "Pirelo",
    "Quessa",
    "Rovane",
    "Selvio",
    "Tirvane",
    "Ulmaro",
    "Vessane",
    "Wolvane",
    "Xarvel",
    "Yelvio",
    "Zorvane",
    "Avrisa",
    "Brolven",
    "Calvesa",
    "Dorvine",
    "Elvaro",
    "Firena",
    "Galmira",
    "Horvel",
    "Ilvesa",
    "Jarmine",
    "Korvel",
    "Lomira",
    "Mervane",
    "Norvisa",
    "Orlavi",
    "Pervina",
    "Quilvar",
    "Resvane",
    "Solvira",
]
ADULTS_F = [
    "Abrisa",
    "Belvina",
    "Corvesa",
    "Delmira",
    "Ervina",
    "Falvesa",
    "Gelvira",
    "Hosmira",
    "Ivrena",
    "Jalvina",
    "Kelmira",
    "Lorvesa",
    "Mavrena",
    "Nelvira",
    "Orvessa",
    "Pelmira",
    "Quorvina",
    "Ravella",
    "Selmara",
    "Tavrena",
    "Ulvina",
    "Varessa",
]
ADULTS_M = [
    "Abrelio",
    "Bormel",
    "Torvex",
    "Dolvar",
    "Ermanto",
    "Falvor",
    "Gormel",
    "Holvar",
    "Ilvaro",
    "Jormel",
    "Kalvor",
    "Lermando",
]
GENDER = {"g01": "f", "g02": "m", "g03": "f", "g04": "m", "g05": "f", "t01": "f", "t02": "m", "t03": "f"}
WORDS = {
    "rel": ("madre", "padre"),
    "the_rel": ("la madre", "el padre"),
    "prof": ("profesora", "profesor"),
    "dear": ("Estimada", "Estimado"),
}
SURNAMES = [
    "Ardavel",
    "Bastrelo",
    "Corvadi",
    "Dalmeno",
    "Esparvel",
    "Ferrozal",
    "Galvendi",
    "Hormaval",
    "Isterbal",
    "Jarvendo",
    "Korbalde",
    "Lomarzu",
    "Malvendi",
    "Norbazal",
    "Oltravi",
    "Pervandi",
    "Quistrabel",
    "Rovendal",
    "Salvetra",
    "Tormendi",
    "Urbavel",
    "Varzendi",
    "Zelmardo",
    "Abrastel",
    "Belmorvi",
    "Castrandel",
    "Dovalzu",
    "Elmorandi",
    "Fervastel",
    "Gorlabi",
    "Halvendi",
    "Irmazal",
    "Joldravi",
    "Kestramel",
    "Lorvandi",
    "Mazelbi",
    "Norvestel",
    "Olbardi",
]
OTHER_GIVEN = [
    "Nessarin",
    "Orvela",
    "Pavrin",
    "Tolvara",
    "Quenari",
    "Bravessa",
    "Dulmero",
    "Fenvira",
    "Gostavel",
    "Hirvana",
    "Jolveris",
    "Selvaro",
]
OTHER_SURNAMES = [
    "Ardovel",
    "Quintavel",
    "Brivandel",
    "Sorbel",
    "Cendroz",
    "Montabrel",
    "Valdreso",
    "Estrabel",
    "Lumvaro",
    "Pazquendi",
    "Torrivel",
    "Zambrel",
]


@dataclass(frozen=True)
class Person:
    pid: str
    role: str
    given: str
    s1: str
    s2: str
    aliases: str = ""
    gender: str = "f"

    @property
    def type(self) -> str:
        return {"student": "STUDENT", "guardian": "GUARDIAN", "staff": "STAFF"}[self.role]


def build_roster(rng: random.Random) -> list[Person]:
    people = [Person(*row, gender=GENDER.get(row[0], "f")) for row in CORE]
    students = []
    used = {(p.given, p.s1, p.s2) for p in people}
    while len(students) < 50:
        given, s1, s2 = rng.choice(YOUTH), *rng.sample(SURNAMES, 2)
        if (given, s1, s2) not in used:
            used.add((given, s1, s2))
            students.append(Person(f"s{len(students) + 11:02d}", "student", given, s1, s2))
    people += students
    for i in range(35):
        child = rng.choice(students)
        gender = "m" if i % 2 else "f"
        given = rng.choice(ADULTS_M if i % 2 else ADULTS_F)
        s1, s2 = (child.s1, rng.choice(SURNAMES)) if i % 2 else (child.s2, rng.choice(SURNAMES))
        people.append(Person(f"g{i + 6:02d}", "guardian", given, s1, s2, gender=gender))
    for i in range(9):
        gender = rng.choice("fm")
        given = rng.choice(ADULTS_M if gender == "m" else ADULTS_F)
        people.append(Person(f"t{i + 4:02d}", "staff", given, *rng.sample(SURNAMES, 2), gender=gender))
    return people


def roster_csv(people: list[Person]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["person_id", "role", "given_names", "surname1", "surname2", "aliases"])
    for p in people:
        writer.writerow([p.pid, p.role, p.given, p.s1, p.s2, p.aliases])
    return buf.getvalue()


# --- structured values ------------------------------------------------------------------------


def fold(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)).lower()


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def phone(rng: random.Random) -> str:
    d = rng.choice("679") + "00000" + f"{rng.randint(1, 999):03d}"  # 600000001-style
    fmt = rng.randrange(6)
    if fmt == 0:
        return f"{d[:3]} {d[3:6]} {d[6:]}"
    if fmt == 1:
        return f"{d[:3]} {d[3:5]} {d[5:7]} {d[7:]}"
    if fmt == 2:
        return d
    if fmt == 3:
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    if fmt == 4:
        return f"+34 {d[:3]} {d[3:6]} {d[6:]}"
    return f"{d[:3]}.{d[3:5]}.{d[5:7]}.{d[7:]}"


def dni(rng: random.Random, *, typo: bool = False) -> str:
    n = f"{rng.randint(1, 9999):08d}"  # 00000042-style
    letter = DNI_LETTERS[int(n) % 23]
    if typo:
        letter = DNI_LETTERS[(DNI_LETTERS.index(letter) + 1) % 23]
    return n + letter


def nie(rng: random.Random) -> str:
    prefix = rng.choice("XYZ")
    n = f"{rng.randint(1, 9999):07d}"
    return prefix + n + DNI_LETTERS[int(str("XYZ".index(prefix)) + n) % 23]


def iban(rng: random.Random) -> str:
    bban = "0000000000" + f"{rng.randint(1, 9999):010d}"
    check = 98 - int("".join(str(int(c, 36)) for c in bban + "ES00")) % 97
    raw = f"ES{check:02d}{bban}"
    return " ".join(raw[i : i + 4] for i in range(0, 24, 4)) if rng.random() < 0.7 else raw


def ccc(rng: random.Random) -> str:
    d = "0000000000" + f"{rng.randint(1, 9999):010d}"
    return f"{d[:4]} {d[4:8]} {d[8:10]} {d[10:]}"


def card(rng: random.Random) -> str:
    body = "400000000000" + f"{rng.randint(1, 999):03d}"
    total = 0
    for i, ch in enumerate(reversed(body)):
        n = int(ch)
        if i % 2 == 0:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    num = body + str((10 - total % 10) % 10)
    return " ".join(num[i : i + 4] for i in range(0, 16, 4))


STREETS = [
    "Velmora",
    "de los Almendros",
    "Brastelo",
    "del Molino Viejo",
    "San Telvaro",
    "Orvanto",
    "Quintaral",
]
PREFIXES = ["C/", "Calle", "Avda.", "Avenida", "Plaza", "Paseo"]


def address(rng: random.Random) -> str:
    out = f"{rng.choice(PREFIXES)} {rng.choice(STREETS)} {rng.randint(1, 140)}"
    if rng.random() < 0.6:
        out += f", {rng.randint(1, 6)}º {rng.choice('ABCD')}"
    if rng.random() < 0.5:
        out += f", 31{rng.randint(0, 99):03d}"
    return out


def url(rng: random.Random) -> str:
    token = "".join(rng.choice("abcdef") for _ in range(6))
    return f"https://example.org/{rng.choice(['fotos', 'autorizacion', 'tareas'])}/{rng.randint(1, 99)}?t={token}"


# --- renderer ---------------------------------------------------------------------------------

PLACEHOLDER = re.compile(
    r"\{(?P<slot>[A-Z]\d?)(?P<op>[.=~])(?P<arg>[^{}]+)\}|\{(?P<kind>[a-z_]+)\}|\{(?P<stype>[A-Z]+):(?P<lit>[^{}]+)\}"
)
STRUCTURED = {
    "phone": ("PHONE", phone),
    "dni": ("ID", dni),
    "dni_typo": ("ID", lambda r: dni(r, typo=True)),
    "nie": ("ID", nie),
    "iban": ("IBAN", iban),
    "ccc": ("IBAN", ccc),
    "card": ("CARD", card),
    "address": ("ADDRESS", address),
    "url": ("URL", url),
}


def person_surface(p: Person, form: str) -> tuple[str, str]:
    """Return (surface, type) for a roster person in the requested form."""
    first_given = p.given.split()[0]
    forms = {
        "full": (f"{p.given} {p.s1} {p.s2}", p.type),
        "short": (f"{p.given} {p.s1}", p.type),
        "inv": (f"{p.s1} {p.s2}, {p.given}", p.type),
        "lower": (fold(f"{first_given} {p.s1}"), p.type),
        "upper": (f"{p.given} {p.s1}".upper(), p.type),
        "first": (first_given, "PERSON"),
        "surnames": (f"{p.s1} {p.s2}", "PERSON"),
        "s1": (p.s1, "PERSON"),
    }
    return forms[form]


def render(template: str, binding: dict[str, Any], rng: random.Random) -> tuple[str, list[dict[str, Any]]]:
    out: list[str] = []
    entities: list[dict[str, Any]] = []
    pos = 0
    for m in PLACEHOLDER.finditer(template):
        out.append(template[pos : m.start()])
        start = sum(len(x) for x in out)
        if m.group("slot"):
            who = binding[m.group("slot")]
            op, arg = m.group("op"), m.group("arg")
            if op == "." and arg in WORDS:
                out.append(WORDS[arg][0 if who.gender == "f" else 1])
                pos = m.end()
                continue
            if op == ".":
                if m.group("slot") == "X":
                    surface = {"full": f"{who[0]} {who[1]}", "first": who[0], "s1": who[1]}[arg]
                    etype, eid = "PERSON", who[2]
                elif arg == "email":
                    surface = f"{fold(who.given.split()[0])}.{fold(who.s1).replace(' ', '')}@example.org"
                    etype, eid = "EMAIL", None
                else:
                    surface, etype = person_surface(who, arg)
                    eid = who.pid
            else:
                surface = arg
                eid = who[2] if m.group("slot") == "X" else who.pid
                etype = "PERSON" if op == "~" or m.group("slot") == "X" else who.type
        elif m.group("kind"):
            kind = m.group("kind")
            if kind == "email":
                p = binding.get("G") or binding.get("S")
                surface = f"familia.{fold(p.s1).replace(' ', '')}{rng.randint(10, 99)}@example.net"
                etype, eid = "EMAIL", None
            else:
                etype, gen = STRUCTURED[kind]
                surface, eid = gen(rng), None
        else:
            surface, etype, eid = m.group("lit"), m.group("stype"), None
        out.append(surface)
        entities.append({"start": start, "end": start + len(surface), "type": etype, "entity_id": eid})
        pos = m.end()
    out.append(template[pos:])
    return "".join(out), entities


def bind(people: dict[str, Person], rng: random.Random, fixed: dict[str, str] | None) -> dict[str, Any]:
    students = [p for p in people.values() if p.role == "student" and p.pid > "s10"]
    staff = [p for p in people.values() if p.role == "staff" and p.pid > "t03"]
    guardians = [p for p in people.values() if p.role == "guardian" and p.pid > "g05"]
    s, s2 = rng.sample(students, 2)
    g, g2 = rng.sample(guardians, 2)
    x = (rng.choice(OTHER_GIVEN), rng.choice(OTHER_SURNAMES))
    binding: dict[str, Any] = {
        "S": s, "S2": s2, "G": g, "G2": g2, "T": rng.choice(staff), "X": (*x, f"x:{fold(x[0])}-{fold(x[1])}"),
    }  # fmt: skip
    for slot, pid in (fixed or {}).items():
        if slot == "X":
            given, _, surname = pid.partition(" ")
            binding["X"] = (given, surname, f"x:{fold(given)}-{fold(surname)}")
        else:
            binding[slot] = people[pid]
    return binding


def validate(doc: dict[str, Any], people: dict[str, Person]) -> None:
    last = 0
    for ent in sorted(doc["entities"], key=lambda e: e["start"]):
        assert ent["start"] >= last, f"{doc['id']}: overlapping gold spans"
        assert ent["end"] > ent["start"], f"{doc['id']}: empty span"
        eid = ent["entity_id"]
        assert eid is None or eid.startswith("x:") or eid in people, f"{doc['id']}: unknown entity id"
        last = ent["end"]


def build_split(
    name: str, groups: list[tuple[str, list[Any], int]], people: dict[str, Person], rng: random.Random
) -> list[dict[str, Any]]:
    docs = []
    for kind, templates, count in groups:
        for i in range(count):
            item = templates[i % len(templates)]
            template, fixed = (item, None) if isinstance(item, str) else item
            text, entities = render(template, bind(people, rng, fixed), rng)
            doc = {"id": f"{name}-{kind}-{i + 1:03d}", "kind": kind, "text": text, "entities": entities}
            validate(doc, people)
            docs.append(doc)
    return docs


def to_jsonl(docs: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(d, ensure_ascii=False, sort_keys=True) + "\n" for d in docs)


def generate() -> dict[str, str]:
    rng = random.Random(SEED)
    roster = build_roster(rng)
    people = {p.pid: p for p in roster}
    gate = build_split(
        "gate",
        [
            ("family_email", EMAILS, 40),
            ("minutes", MINUTES, 30),
            ("chat", CHATS, 30),
            ("adversarial", ADVERSARIAL, len(ADVERSARIAL)),
        ],
        people,
        rng,
    )
    challenge = build_split("challenge", [("adversarial", CHALLENGE, 2 * len(CHALLENGE))], people, rng)
    injection = build_split("injection", [("adversarial", INJECTION, len(INJECTION))], people, rng)
    return {
        "roster.csv": roster_csv(roster),
        "gate.jsonl": to_jsonl(gate),
        "challenge.jsonl": to_jsonl(challenge),
        "injection.jsonl": to_jsonl(injection),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if committed files are stale")
    args = parser.parse_args(argv)
    files = generate()
    stale = [
        name
        for name, content in files.items()
        if not (HERE / name).exists() or (HERE / name).read_text(encoding="utf-8") != content
    ]
    if args.check:
        for name in stale:
            print(f"stale: golden/{name} (run: python golden/generate.py)", file=sys.stderr)
        return 1 if stale else 0
    for name, content in files.items():
        (HERE / name).write_text(content, encoding="utf-8")
    counts = {name: content.count("\n") for name, content in files.items()}
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
