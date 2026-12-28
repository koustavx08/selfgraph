from __future__ import annotations

import asyncio
from contextlib import suppress

import pytest
from helpers import make_store, run, unique_ns

from selfgraph import Extraction, SelfGraph
from selfgraph.errors import ValidationError
from selfgraph.models import InsertWarning

BASE = "Mara Lind owns the Billing Service. The Billing Service runs in Zurich and depends on Queue Seven."
NEXT = "Omar Reed owns the Billing Service. The Billing Service runs in Zurich."


def later(**options) -> SelfGraph:
    return SelfGraph(make_store(), namespace=unique_ns("facts-later"), **options)


class Counting:
    def __init__(self, before=None):
        self.calls, self.before = 0, before

    async def extract(self, document):
        self.calls += 1
        if self.before is not None:
            await self.before(document.text)
        words = [word for word in document.text.split() if word.isalnum()]
        ends = [{"type": "Thing", "name": words[0]}, {"type": "Thing", "name": words[-1]}]
        link = {"from_entity": f"thing:{words[0]}", "type": "LEADS_TO", "to_entity": f"thing:{words[-1]}"}
        return Extraction.model_validate({"entities": ends, "relations": [link]})


async def nodes(graph: SelfGraph, label: str) -> list[dict]:
    found: list[dict] = []
    while page := await graph.store.match_nodes(graph.namespace, label, skip=len(found), limit=500):
        found += page
    return found


async def dump(graph: SelfGraph) -> dict[str, list]:
    keep = {
        "Entity": ("id", "name", "aliases", "properties_json", "source_count"),
        "Evidence": ("target_id", "source_version", "chunk_id", "quote", "start_offset"),
        "Chunk": ("id", "text", "start_offset"),
        "SourceCountWitness": ("id", "count", "evidence"),
    }
    found = {k: sorted(str([row.get(p) for p in props]) for row in await nodes(graph, k)) for k, props in keep.items()}
    relations = [r async for r in graph.relations.iterate()]
    versions = [{**row, "created_at": None, "ns": None} for row in await nodes(graph, "SourceVersion")]
    found["SourceVersion"] = sorted(str(sorted(row.items(), key=str)) for row in versions)
    return {**found, "relations": sorted(str((r.id, r.revision, r.properties, r.source_count)) for r in relations)}


async def states(graph: SelfGraph) -> dict[str, str]:
    return {row.source_id: row.state for row in await graph.insert.waiting()}


@pytest.mark.parametrize("insert", ["text", "sync"])
def test_inserting_a_waiting_text_builds_it(insert):
    async def main():
        normal, saved = later(), later()
        await normal.insert.text(BASE, source_id="a")
        result = await saved.insert.text(BASE, source_id="a", facts="later")
        assert result.relations == [] and result.entities == []
        assert [h.passage.source_id for h in (await saved.search("Zurich")).hits] == ["a"]
        assert await states(saved) == {"a": "waiting"}
        await (saved.insert.sync({"a": BASE}) if insert == "sync" else saved.insert.text(BASE, source_id="a"))
        assert await saved.insert.waiting() == [] and await dump(saved) == await dump(normal)

    run(main())


def test_facts_an_older_version_wrote_end_the_wait():
    async def main():
        graph = later(extractor=Counting())
        await graph.insert.text(BASE, source_id="a", facts="later")
        [row] = await nodes(graph, "SourceVersion")
        await graph.store.upsert_node(graph.namespace, "SourceVersion", row["id"], {**row, "incomplete": None})
        assert await graph.insert.waiting() == []

    run(main())


def test_a_replaced_text_never_gets_facts():
    async def main():
        normal, saved = later(), later()
        for graph in (normal, saved):
            await graph.insert.text(BASE, source_id="a")
        await normal.insert.text(NEXT, source_id="a", replace_source=True)
        await saved.insert.text("Old Draft owns Bad Idea.", source_id="a", facts="later", replace_source=True)
        assert (await saved.relations.list()).items == []
        await saved.insert.text(NEXT, source_id="a", facts="later", replace_source=True)
        assert (await saved.search("Draft")).hits == [] and (await saved.search("Omar")).hits
        assert len(await saved.insert.waiting()) == 1
        await saved.insert.text(NEXT, source_id="a")
        ours, theirs = [{r.id for r in (await g.relations.list()).items} for g in (saved, normal)]
        assert ours == theirs and "bad" not in str(await nodes(saved, "Entity")).lower()

    run(main())


def test_saving_the_same_text_again_keeps_its_facts():
    async def main():
        graph = later()
        await graph.insert.text(BASE, source_id="a")
        before = await dump(graph)
        await graph.insert.text(BASE, source_id="a", facts="later", replace_source=True)
        assert await dump(graph) == before and await graph.insert.waiting() == []

    run(main())


def test_a_text_stored_without_facts_waits_whatever_its_chunking_was():
    async def main():
        graph = later()
        await graph.insert.text(f"# Notes\n\n{BASE}", source_id="a", extraction="off")
        await graph.insert.text(f"# Notes\n\n{BASE}", source_id="a", facts="later", chunking="markdown")
        assert await states(graph) == {"a": "waiting"}

    run(main())


def test_a_save_that_stops_part_way_leaves_no_text_without_its_mark(monkeypatch):
    async def main():
        for stop in range(1, 20):
            graph, writes = later(), []
            await graph.initialize()

            def stopping(write, writes=writes, stop=stop):
                async def run(*args, **options):
                    writes.append(write.__name__)
                    if len(writes) == stop:
                        raise RuntimeError("stopped")
                    return await write(*args, **options)

                return run

            for name in ("upsert_node", "upsert_nodes", "create_edges"):
                monkeypatch.setattr(graph.store, name, stopping(getattr(graph.store, name)))
            monkeypatch.setattr(
                graph.store,
                "hold_writes",
                lambda: pytest.fail("the source is not new or has no facts yet"),
                raising=False,
            )
            with suppress(RuntimeError):
                await graph.insert.text(BASE, source_id="a", replace_source=True, facts="later")
            assert {row["facts_state"] for row in await nodes(graph, "SourceVersion")} <= {"waiting"}
            writes += [""] * stop
            await graph.insert.text(BASE, source_id="a", replace_source=True, facts="later")
            assert await states(graph) == {"a": "waiting"}
        await graph.insert.text(BASE, source_id="a", replace_source=True, facts={})
        assert await states(graph) == {}

    run(main())


def test_close_waits_for_the_list_of_waiting_texts(monkeypatch):
    async def main():
        graph = later()
        await graph.insert.text(BASE, source_id="a", facts="later")
        entered, gate, read = asyncio.Event(), asyncio.Event(), graph.store.match_nodes

        async def held(*args, **options):
            entered.set()
            await gate.wait()
            return await read(*args, **options)

        monkeypatch.setattr(graph.store, "match_nodes", held)
        listing = asyncio.create_task(graph.insert.waiting())
        await entered.wait()
        closing = asyncio.create_task(graph.close())
        await asyncio.sleep(0.05)
        assert not closing.done()
        gate.set()
        await closing
        assert [row.source_id for row in await listing] == ["a"]

    run(main())


GIVEN = {"entities": [{"type": "Thing", "name": "Alpha"}, {"type": "Thing", "name": "Omega"}]}
GIVEN["relations"] = [{"from_entity": "thing:alpha", "type": "LEADS_TO", "to_entity": "thing:omega"}]


@pytest.mark.parametrize("before", ["extracted", "given", "waiting", "failed", "replaced", "erased"])
def test_a_save_brings_a_text_back_that_was_retired_replaced_or_erased(before):
    async def main():
        text = "Alpha leads to Omega"
        graph, normal = later(extractor=Counting()), later(extractor=Counting())
        facts = {"given": GIVEN, "waiting": "later", "failed": "later"}.get(before)
        await graph.insert.text(text, source_id="a", facts=facts)
        if before == "replaced":
            await graph.insert.text("Beta leads to Gamma", source_id="a", replace_source=True)
            await normal.insert.text("Beta leads to Gamma", source_id="a")
        elif before == "failed":
            [row] = await nodes(graph, "SourceVersion")
            await graph.store.upsert_node(graph.namespace, "SourceVersion", row["id"], {**row, "facts_state": "failed"})
        if before != "replaced":
            await (graph.sources.erase("a") if before == "erased" else graph.sources.retire("a"))
        await graph.insert.text(text, source_id="a", facts="later")
        assert await states(graph) == {"a": "waiting"}
        assert (await graph.sources.get("a")).retired_at is None
        assert text in [hit.passage.text for hit in (await graph.search("Alpha")).hits if hit.passage]
        await graph.insert.text(text, source_id="a")
        await normal.insert.text(text, source_id="a")
        found = [sorted((r.id, r.source_count) for r in (await g.relations.list()).items) for g in (graph, normal)]
        assert found[0] == found[1] and await states(graph) == {}

    run(main())


def test_a_text_with_given_facts_has_its_facts():
    async def main():
        for replace in (False, True):
            graph, options = later(), {"source_id": "a", "replace_source": replace}
            await graph.insert.text("Alpha leads to Omega", facts=GIVEN, **options)
            again = await graph.insert.text("Alpha leads to Omega", facts="later", **options)
            assert [w.code for w in again.warnings] == ["source_unchanged"] and await states(graph) == {}
            for other in ({"metadata": {"k": 1}}, {"event_time": "2024-01-01"}, {"force": True}):
                await graph.insert.text("Alpha leads to Omega", facts="later", **options, **other)
                assert await states(graph) == {"a": "waiting"}
                await graph.insert.text("Alpha leads to Omega", facts=GIVEN, **options)
        graph = later()
        await graph.insert.text("Alpha leads to Omega", source_id="empty", facts={})
        await graph.insert.facts(GIVEN, source_id="apart")
        for source_id in ("empty", "apart"):
            await graph.insert.text("Alpha leads to Omega", source_id=source_id, facts="later")
        assert await states(graph) == {"empty": "waiting", "apart": "waiting"}

    run(main())


def test_later_refuses_options_the_build_would_lose():
    async def main():
        graph = later()
        for options in (
            {"facts": "later", "resolver": "exact"},
            {"facts": "later", "extraction": "regex"},
            {"facts": "soon"},
        ):
            with pytest.raises(ValidationError) as caught:
                await graph.insert.text("a", source_id="a", **options)
            assert caught.value.field == "facts"

    run(main())


def test_a_source_with_a_failed_chunk_keeps_what_it_got_and_counts_as_failed():
    class Half(Counting):
        def pop_warnings(self):
            return [InsertWarning(code="extraction_partial_failure", message="chunk 1 failed", chunk_id="c1")]

    async def main():
        graph = later(extractor=Half())
        await graph.insert.text("Alpha leads to Omega", source_id="a", facts="later")
        assert await states(graph) == {"a": "waiting"}
        await graph.insert.text("Alpha leads to Omega", source_id="a")
        assert len((await graph.relations.list()).items) == 1 and await states(graph) == {"a": "failed"}

    run(main())


def test_a_version_that_failed_in_part_is_finished_and_not_only_added_to():
    class Half(Counting):
        failing = True

        def pop_warnings(self):
            failed = InsertWarning(code="extraction_partial_failure", message="chunk 1 failed", chunk_id="c1")
            return [failed] if self.failing else []

    class Other:
        async def extract(self, document):
            return Extraction.model_validate({"entities": [{"type": "Thing", "name": "Alpha"}]})

    async def main():
        half = Half()
        graph = later(extractor=half)
        await graph.insert.text("Alpha leads to Omega", source_id="a")
        await graph.insert.text("Alpha leads to Omega", source_id="a", facts="later")
        assert await states(graph) == {"a": "waiting"} and len((await graph.relations.list()).items) == 1
        other = SelfGraph(graph.store, namespace=graph.namespace, extractor=Other())
        await other.insert.text("Alpha leads to Omega", source_id="a")
        assert (await graph.relations.list()).items == [] and await states(graph) == {}

    run(main())
