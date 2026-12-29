from __future__ import annotations

import asyncio
import random

from selfgraph import Extraction, SelfGraph, SQLiteStore, preference_id, relation_id
from selfgraph._serde import json_iso, now

ENDS = {
    "team:core": "Team",
    "team:web": "Team",
    "city:oslo": "City",
    "city:rome": "City",
    "city:bern": "City",
    "person:ann": "Person",
    "food:rice": "Food",
    "tool:saw": "Tool",
    "tool:axe": "Tool",
}
ONE_CITY = {
    "entities": [{"name": "Team"}, {"name": "City"}],
    "relations": [{"type": "LEADS_TO", "from": {"types": ["Team"], "max_count": 1}}],
}
OLD, MID, NEW = "2024-01-01T00:00:00Z", "2024-06-01T00:00:00Z", "2024-07-01T00:00:00Z"


def link(start: str, type: str, end: str, at: str | None = None) -> dict:
    return {"relations": [{"from_entity": start, "type": type, "to_entity": end, "event_time": at}]}


def likes(stance: str, at: str | None = None) -> dict:
    ends = {"subject_entity": "person:ann", "key": "food", "value_entity": "food:rice"}
    return {"preferences": [{**ends, "stance": stance, "event_time": at}]}


SAW, AXE = link("person:ann", "USES", "tool:saw"), link("person:ann", "USES", "tool:axe")
OSLO, ROME = link("team:core", "LEADS_TO", "city:oslo"), link("team:core", "LEADS_TO", "city:rome")
WEB = {start: link("team:web", "LEADS_TO", f"city:{start}")["relations"] for start in ("oslo", "bern")}
LATEST = {"schema": ONE_CITY, "contradiction": "supersede"}
BOTH = [*likes("preference")["preferences"], *likes("disinterest", OLD)["preferences"]]
RESTATED = {"A": ("city:oslo", OLD), "B": ("city:rome", MID), "C": ("city:oslo", NEW)}
FALL, BERN = link("team:core", "LEADS_TO", "city:rome", MID), link("team:core", "LEADS_TO", "city:bern", NEW)
CASES = {
    "shared": ({"A": SAW, "B": AXE}, {}),
    "shared, supersede": ({"A": SAW, "B": AXE}, LATEST),
    "shared, one dated": ({"A": link("person:ann", "USES", "tool:saw", OLD), "B": SAW}, {}),
    "max_count": ({"A": OSLO, "B": ROME, "C": link("team:core", "LEADS_TO", "city:bern")}, LATEST),
    "max_count, dated": ({"A": link("team:core", "LEADS_TO", "city:oslo", MID), "B": ROME}, LATEST),
    "restated": ({name: link("team:core", "LEADS_TO", *to) for name, to in RESTATED.items()}, LATEST),
    "two dates": ({"A": {"relations": [*FALL["relations"], *BERN["relations"]]}, "B": FALL}, LATEST),
    "two teams": (
        {"A": {"relations": [*OSLO["relations"], *WEB["bern"]]}, "B": ROME, "C": {"relations": WEB["oslo"]}},
        LATEST,
    ),
    "aliases": ({"A": {**SAW, "aliases": ["Annie"]}, "B": {**SAW, "aliases": ["A. Lind", "Annie"]}}, {}),
    "stance": ({"A": likes("preference"), "B": likes("disinterest")}, {}),
    "stance, dated": ({"A": likes("preference", MID), "B": likes("disinterest", OLD)}, {}),
    "both stances": ({"A": {"preferences": BOTH}, "B": likes("disinterest"), "C": likes("preference", MID)}, {}),
    "moved": ({"A": likes("preference", OLD), "B": likes("disinterest", MID), "C": likes("preference", NEW)}, {}),
}
KNOWN = [
    ("shared", "x A later > y A > y retire"),
    ("shared", "x A > y A later > x retire"),
    ("shared", "y A later > x A > x B later"),
    ("shared", "x A later > y A > end A"),
    ("shared", "x A later > hand A > build > x erase"),
    ("shared, supersede", "x B later > build1 > x retire > x B later"),
    ("shared, supersede", "x A later > build > x retire > y A"),
    ("shared, one dated", "x B > x A later"),
    ("shared, one dated", "x A > y A later > x retire"),
    ("shared, one dated", "x B > x A later > y A > x B later"),
    ("max_count", "x A later > y B > y A"),
    ("max_count", "x A later > y B"),
    ("max_count", "y A > x B > z A later"),
    ("max_count", "x B later > y A later > z A"),
    ("max_count, dated", "x B later > y A"),
    ("max_count, dated", "z A > y A later > z B > build1 > z A later"),
    ("max_count, dated", "z A > y B later > z B later > build > x A later > z retire > y erase"),
    ("max_count, dated", "x A later > y A > y B"),
    ("aliases", "x A later > y B > x retire"),
    ("aliases", "y B > x A later > y A > x B > build"),
    ("stance", "x A later > y B > y retire"),
    ("stance", "y B later > build > z B later > x A later > y A > y B later > y retire"),
    ("stance", "z B > y A > x A later > y B later > y B"),
    ("stance", "x B later > build > z A > z B > z A later > z A"),
    ("stance", "x A later > y B later > z A"),
    ("stance", "x B later > y B > x erase > z A > x B > z retire > z A later"),
    ("stance, dated", "x A later > y A > y B"),
    ("stance, dated", "y A > y retire > y B > z A later > x A > x B > x A > x B"),
    ("stance, dated", "x A later > y B > z A later > z A > z erase"),
    ("max_count", "x B later > hand A > end A"),
    ("max_count", "x A later > hand B"),
    ("max_count", "x B later > y A > build > x retire > y B"),
    ("restated", "x A > y B > y erase > z B later > w C"),
    ("restated", "y B later > x A > x B > y B later > z C"),
    ("two teams", "v C later > x A later > y B"),
    ("two dates", "x B > x retire > z B later"),
    ("two dates", "y A > y B later"),
    ("max_count", "z A > y B later > x A later"),
    ("max_count", "z A > y B later > x A later > w B later > v A later"),
    ("max_count", "z B > y C later > x A later > w B later"),
    ("max_count", "z B > y A later > x B later > y erase"),
    ("stance", "z A > y B later > x A later"),
    ("stance", "x A later > hand B"),
    ("stance", "x B later > hand A > build > delete A > x retire"),
    ("stance", "x A later > mark > y B > build > delete B > dated B"),
    ("both stances", "x A later > y C > y erase"),
    ("both stances", "y A > y B > z C later > x C"),
    ("moved", "x A > y B > y erase > z B later > w C"),
    ("moved", "y B later > x A > build > z B later > y erase"),
]


class Reads:
    def __init__(self, texts: dict[str, dict]) -> None:
        self.texts = texts

    async def extract(self, document):
        return stated(self.texts[document.text.split()[-1]])


def stated(text: dict) -> Extraction:
    facts = dict(text)
    names = {"person:ann": facts.pop("aliases", [])}
    ids = [v for row in sum(facts.values(), []) for k, v in row.items() if k.endswith("_entity")]
    ends = [(eid, {"type": ENDS[eid], "name": eid.split(":")[1].title()}) for eid in ids]
    entities = [{**end, "aliases": names.get(eid, [])} for eid, end in ends]
    return Extraction.model_validate({**facts, "entities": entities})


async def by_hand(graph: SelfGraph, what: str, text: dict, mark: str) -> None:
    """Write the facts of a text without a source or with the date of the mark, or delete or end its first fact."""
    kind, facts = next((k, rows) for k, rows in text.items() if k != "aliases")
    if what in ("hand", "dated"):
        dated = {kind: [{**row, "event_time": mark} for row in facts]}
        source = {"source_id": "dated"} if what == "dated" else {}
        await graph.insert.facts(stated(dated if source else text), **source)
    elif kind == "relations":
        link = relation_id(facts[0]["from_entity"], facts[0]["type"], facts[0]["to_entity"])
        await (graph.relations.end(link) if what == "end" else graph.relations.delete(link))
    else:
        await graph.preferences.delete(preference_id("person:ann", facts[0]["stance"], "food", "food:rice"))


def never_built(steps: list[str]) -> set[int]:
    """The saves whose text was replaced, retired, or erased before a build, so they never had facts."""
    text: dict[str, str] = {}
    waits: dict[str, list[int]] = {}
    lost: set[int] = set()
    for i, step in enumerate(steps):
        source, _, what = step.partition(" ")
        if step == "build":
            waits.clear()
        elif step == "build1":
            waits.pop(min(waits, key=lambda s: waits[s][0]), None) if waits else None
        elif what and text.get(source) == what[0]:
            if what.endswith("later") and source in waits:
                waits[source].append(i)
            elif not what.endswith("later"):
                waits.pop(source, None)
        elif what:
            lost.update(waits.pop(source, ()))
            text[source] = what[0]
            if what.endswith("later"):
                waits[source] = [i]
    return lost


async def play(case: str, steps: list[str], late: bool) -> tuple | None:
    """Run the steps with or without facts="later" and list the current facts, or None when a step cannot run."""
    texts, options = CASES[case]
    empty = set() if late else never_built(steps)
    mark = json_iso(now())
    async with SelfGraph(SQLiteStore(":memory:"), extractor=Reads(texts), **options) as graph:
        for i, step in enumerate(steps):
            source, _, what = step.partition(" ")
            if step.startswith("build"):
                if late:
                    await finish(graph, 1 if step == "build1" else None)
            elif step == "mark":
                mark = json_iso(now())
            elif source in ("hand", "dated", "delete", "end"):
                await by_hand(graph, source, texts[what], mark)
            elif what in ("retire", "erase"):
                if await graph.sources.get(source) is None:
                    return None
                await getattr(graph.sources, what)(source)
            else:
                facts = {} if i in empty else "later" if late and what.endswith("later") else None
                await graph.insert.text(f"text {what[0]}", source_id=source, facts=facts, replace_source=True)
        await finish(graph, None)
        relations = sorted((r.id, r.source_count) for r in (await graph.relations.list()).items)
        ann = await graph.store.get_node(graph.namespace, "Entity", "person:ann") or {}
        aliases = [sorted(ann.get("aliases") or []), ann.get("source_aliases_json")]
        return relations, sorted(p.id for p in (await graph.preferences.list("person:ann")).items), aliases


async def finish(graph: SelfGraph, limit: int | None) -> None:
    for saved in (await graph.insert.waiting())[:limit]:
        version = await graph.store.get_node(graph.namespace, "Chunk", f"{saved.source_version}:chunk:0")
        await graph.insert.text(version["text"], source_id=saved.source_id)


def standing(steps: list[str]) -> list[str]:
    """The last text of each source, in the order they were said, for steps where a withdrawn text left its date."""
    said: dict[str, str] = {}
    for source, _, what in (step.partition(" ") for step in steps):
        if what and said.get(source) != what[0]:
            said.pop(source, None)
            if what not in ("retire", "erase"):
                said[source] = what[0]
    return [f"{source} {text}" for source, text in said.items()]


def test_random_orders_and_known_ones_give_the_facts_of_normal_inserts():
    rng = random.Random(5)
    texts = ("A later", "A", "B later", "B", "retire", "erase")
    moves = [*(f"{s} {what}" for s in "xyz" for what in texts), "build", "build1"]

    async def differ(case: str, steps: list[str]) -> bool | None:
        normal = await play(case, steps, False)
        if normal is None or (late := await play(case, steps, True)) == normal:
            return None if normal is None else False
        return "mark" in steps or late != await play(case, standing(steps), False)

    async def main():
        wrong = [(case, steps) for case, steps in KNOWN if await differ(case, steps.split(" > ")) is not False]
        for case in ("shared", "shared, supersede", "shared, one dated", "aliases", "stance"):
            checked = 0
            while checked < 40:
                steps = [rng.choice(moves) for _ in range(rng.randint(3, 7))]
                if any(step.endswith("later") for step in steps) and (found := await differ(case, steps)) is not None:
                    checked += 1
                    wrong += [(case, " > ".join(steps))] if found else []
        assert wrong == []

    asyncio.run(main())
