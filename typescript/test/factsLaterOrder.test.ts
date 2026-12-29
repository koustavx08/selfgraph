import { expect, it } from "vitest";
import {
  type InsertTextOptions,
  preferenceId,
  relationId,
  SelfGraph,
  type SelfGraphOptions,
  SQLiteStore,
} from "../src/index.js";
import { deepEqual } from "../src/internal/py.js";

const SQLITE = Boolean(process.getBuiltinModule?.("node:sqlite"));
type Facts = { relations?: Link[]; preferences?: Stance[]; aliases?: string[] };
type Link = { from_entity: string; type: string; to_entity: string; event_time: string | null };
type Stance = { subject_entity: string; key: string; value_entity: string; stance: string; event_time: string | null };
const TYPES: Record<string, string> = {
  "team:core": "Team",
  "team:web": "Team",
  "city:oslo": "City",
  "city:rome": "City",
  "city:bern": "City",
  "person:ann": "Person",
  "food:rice": "Food",
  "tool:saw": "Tool",
  "tool:axe": "Tool",
};
const ONE_CITY = {
  entities: [{ name: "Team" }, { name: "City" }],
  relations: [{ type: "LEADS_TO", from: { types: ["Team"], max_count: 1 } }],
};
const [OLD, MID, NEW] = ["2024-01-01T00:00:00Z", "2024-06-01T00:00:00Z", "2024-07-01T00:00:00Z"];
const link = (from_entity: string, type: string, to_entity: string, event_time: string | null = null): Facts => ({
  relations: [{ from_entity, type, to_entity, event_time }],
});
const likes = (stance: string, event_time: string | null = null): Facts => ({
  preferences: [{ subject_entity: "person:ann", key: "food", value_entity: "food:rice", stance, event_time }],
});
const uses = (tool: string, at: string | null = null) => link("person:ann", "USES", tool, at);
const leads = (city: string, at: string | null = null) => link("team:core", "LEADS_TO", city, at);
const web = (city: string) => link("team:web", "LEADS_TO", city);
const FALL = leads("city:rome", MID);
const LATEST: SelfGraphOptions = { schema: ONE_CITY, contradiction: "supersede" };
const CASES: Record<string, [Record<string, Facts>, SelfGraphOptions]> = {
  shared: [{ A: uses("tool:saw"), B: uses("tool:axe") }, {}],
  "shared, supersede": [{ A: uses("tool:saw"), B: uses("tool:axe") }, LATEST],
  "shared, one dated": [{ A: uses("tool:saw", OLD), B: uses("tool:saw") }, {}],
  max_count: [{ A: leads("city:oslo"), B: leads("city:rome"), C: leads("city:bern") }, LATEST],
  "max_count, dated": [{ A: leads("city:oslo", MID), B: leads("city:rome") }, LATEST],
  restated: [{ A: leads("city:oslo", OLD), B: leads("city:rome", MID), C: leads("city:oslo", NEW) }, LATEST],
  "two dates": [{ A: { relations: [...FALL.relations!, ...leads("city:bern", NEW).relations!] }, B: FALL }, LATEST],
  "two teams": [
    {
      A: { relations: [...leads("city:oslo").relations!, ...web("city:bern").relations!] },
      B: leads("city:rome"),
      C: web("city:oslo"),
    },
    LATEST,
  ],
  aliases: [
    { A: { ...uses("tool:saw"), aliases: ["Annie"] }, B: { ...uses("tool:saw"), aliases: ["A. Lind", "Annie"] } },
    {},
  ],
  stance: [{ A: likes("preference"), B: likes("disinterest") }, {}],
  "stance, dated": [{ A: likes("preference", MID), B: likes("disinterest", OLD) }, {}],
  "stance, said again": [{ A: likes("preference", MID), B: likes("disinterest", OLD) }, {}],
  "both stances": [
    {
      A: { preferences: [...likes("preference").preferences!, ...likes("disinterest", OLD).preferences!] },
      B: likes("disinterest"),
      C: likes("preference", MID),
    },
    {},
  ],
  moved: [{ A: likes("preference", OLD), B: likes("disinterest", MID), C: likes("preference", NEW) }, {}],
};
const KNOWN = [
  ["shared", "x A later > y A > y retire"],
  ["shared", "x A > y A later > x retire"],
  ["shared", "y A later > x A > x B later"],
  ["shared", "x A later > y A > end A"],
  ["shared", "x A later > hand A > build > x erase"],
  ["shared, supersede", "x B later > build1 > x retire > x B later"],
  ["shared, supersede", "x A later > build > x retire > y A"],
  ["shared, one dated", "x B > x A later"],
  ["shared, one dated", "x A > y A later > x retire"],
  ["shared, one dated", "x B > x A later > y A > x B later"],
  ["max_count", "x A later > y B > y A"],
  ["max_count", "x A later > y B"],
  ["max_count", "y A > x B > z A later"],
  ["max_count", "x B later > y A later > z A"],
  ["max_count, dated", "x B later > y A"],
  ["max_count, dated", "z A > y A later > z B > build1 > z A later"],
  ["max_count, dated", "z A > y B later > z B later > build > x A later > z retire > y erase"],
  ["max_count, dated", "x A later > y A > y B"],
  ["aliases", "x A later > y B > x retire"],
  ["aliases", "y B > x A later > y A > x B > build"],
  ["stance", "x A later > y B > y retire"],
  ["stance", "y B later > build > z B later > x A later > y A > y B later > y retire"],
  ["stance", "z B > y A > x A later > y B later > y B"],
  ["stance", "x B later > build > z A > z B > z A later > z A"],
  ["stance", "x A later > y B later > z A"],
  ["stance", "x B later > y B > x erase > z A > x B > z retire > z A later"],
  ["stance, dated", "x A later > y A > y B"],
  ["stance, dated", "y A > y retire > y B > z A later > x A > x B > x A > x B"],
  ["stance, dated", "x A later > y B > z A later > z A > z erase"],
  ["max_count", "x B later > hand A > end A"],
  ["max_count", "x A later > hand B"],
  ["max_count", "x B later > y A > build > x retire > y B"],
  ["restated", "x A > y B > y erase > z B later > w C"],
  ["restated", "y B later > x A > x B > y B later > z C"],
  ["two teams", "v C later > x A later > y B"],
  ["two dates", "x B > x retire > z B later"],
  ["two dates", "y A > y B later"],
  ["max_count", "z A > y B later > x A later"],
  ["max_count", "z A > y B later > x A later > w B later > v A later"],
  ["max_count", "z B > y C later > x A later > w B later"],
  ["max_count", "z B > y A later > x B later > y erase"],
  ["stance", "z A > y B later > x A later"],
  ["stance", "x A later > hand B"],
  ["stance", "x B later > hand A > build > delete A > x retire"],
  ["stance", "x A later > mark > y B > build > delete B > dated B"],
  ["both stances", "x A later > y C > y erase"],
  ["both stances", "y A > y B > z C later > x C"],
  ["moved", "x A > y B > y erase > z B later > w C"],
  ["moved", "y B later > x A > build > z B later > y erase"],
] as const;

/** The next millisecond of the clock, reached with one still to come before the step after it. */
async function nextMs(): Promise<number> {
  const at = Date.now() + 1;
  while (Date.now() <= at) await new Promise((resolve) => setTimeout(resolve, 1));
  return at;
}

/** The saves whose text was replaced, retired, or erased before a build, so they never had facts. */
function neverBuilt(steps: string[]): Set<number> {
  const text = new Map<string, string>();
  const waits = new Map<string, number[]>();
  const lost = new Set<number>();
  for (const [i, step] of steps.entries()) {
    const [source = "", what = "", later] = step.split(" ");
    if (step === "build") waits.clear();
    else if (step === "build1") waits.delete([...waits].sort((a, b) => a[1][0]! - b[1][0]!)[0]?.[0] ?? "");
    else if (what && text.get(source) === what) {
      if (!later) waits.delete(source);
      else waits.get(source)?.push(i);
    } else if (what) {
      for (const saved of waits.get(source) ?? []) lost.add(saved);
      waits.delete(source);
      text.set(source, what);
      if (later) waits.set(source, [i]);
    }
  }
  return lost;
}

const finish = async (graph: SelfGraph, limit: number | null) => {
  for (const saved of (await graph.insert.waiting()).slice(0, limit ?? undefined)) {
    const passage = await graph.store.getNode(graph.namespace, "Chunk", `${saved.source_version}:chunk:0`);
    await graph.insert.text(passage!.text as string, { source_id: saved.source_id });
  }
};

/** The extraction of a text's facts, with the entities they name. */
function stated({ aliases = [], ...facts }: Facts) {
  const ids = [...JSON.stringify(facts).matchAll(/_entity":"([^"]+)"/g)].map((match) => match[1]!);
  const entities = ids.map((id) => ({
    type: TYPES[id]!,
    name: id.split(":")[1]!,
    aliases: id === "person:ann" ? aliases : [],
  }));
  return { ...facts, entities } as never;
}

/** Write the facts of a text without a source or with the date of the mark, or delete or end its first fact. */
async function byHand(graph: SelfGraph, what: string, text: Facts, mark: string): Promise<void> {
  const { relations: [link] = [], preferences: [stance] = [] } = text;
  if (what === "hand") await graph.insert.facts(stated(text));
  else if (what === "dated") {
    const dated = stance
      ? { preferences: [{ ...stance, event_time: mark }] }
      : { relations: [{ ...link!, event_time: mark }] };
    await graph.insert.facts(stated(dated), { source_id: "dated" });
  } else if (stance) await graph.preferences.delete(preferenceId("person:ann", stance.stance, "food", "food:rice"));
  else await graph.relations[what as "end" | "delete"](relationId(link!.from_entity, link!.type, link!.to_entity));
}

/** Run one step, and tell whether it can run. */
async function take(graph: SelfGraph, step: string, late: boolean, empty: boolean): Promise<boolean> {
  const [source = "", what = "", later] = step.split(" ");
  if (step.startsWith("build")) {
    if (late) await finish(graph, step === "build1" ? 1 : null);
  } else if (what === "retire" || what === "erase") {
    if ((await graph.sources.get(source)) === null) return false;
    await graph.sources[what](source);
  } else {
    const facts: InsertTextOptions["facts"] = empty ? {} : late && later ? "later" : null;
    await graph.insert.text(`text ${what}`, { source_id: source, facts, replace_source: true });
  }
  return true;
}

/** Run the steps with or without facts "later" and list the current facts, or null when a step cannot run. */
async function play(name: string, steps: string[], late: boolean): Promise<unknown> {
  const [texts, options] = CASES[name]!;
  const extract = async (document: { text: string }) => stated(texts[document.text.split(" ").at(-1)!]!);
  const empty = late ? new Set<number>() : neverBuilt(steps);
  const graph = new SelfGraph(new SQLiteStore(":memory:"), { extractor: { extract }, ...options });
  try {
    let mark = new Date().toISOString();
    for (const [i, step] of steps.entries()) {
      const [what = "", name = ""] = step.split(" ");
      if (step === "mark") mark = new Date(await nextMs()).toISOString();
      else if (["hand", "dated", "delete", "end"].includes(what)) await byHand(graph, what, texts[name]!, mark);
      else if (!(await take(graph, step, late, empty.has(i)))) return null;
    }
    await finish(graph, null);
    const relations = (await graph.relations.list()).items.map((r) => [r.id, r.source_count]);
    const ann = await graph.store.getNode(graph.namespace, "Entity", "person:ann");
    const aliases = [[...((ann?.aliases as string[]) ?? [])].sort(), ann?.source_aliases_json ?? null];
    return [relations.sort(), (await graph.preferences.list("person:ann")).items.map((p) => p.id).sort(), aliases];
  } finally {
    await graph.close();
  }
}

/** The last text of each source, in the order they were said, for steps where a withdrawn text left its date. */
function standing(steps: string[]): string[] {
  const said = new Map<string, string>();
  for (const [source = "", what] of steps.map((step) => step.split(" "))) {
    if (!what || said.get(source) === what) continue;
    said.delete(source);
    if (what !== "retire" && what !== "erase") said.set(source, what);
  }
  return [...said].map(([source, text]) => `${source} ${text}`);
}

it.skipIf(!SQLITE)(
  "random orders and known ones give the facts of normal inserts",
  async () => {
    let seed = 7;
    const pick = <T>(from: readonly T[]): T => {
      seed = (seed * 1103515245 + 12345) % 2147483648;
      return from[Math.floor((seed / 2147483648) * from.length)]!;
    };
    const differs = async (name: string, steps: string[]): Promise<boolean | null> => {
      const normal = await play(name, steps, false);
      if (normal === null) return null;
      const late = await play(name, steps, true);
      if (deepEqual(late, normal)) return false;
      return steps.includes("mark") || !deepEqual(late, await play(name, standing(steps), false));
    };
    const texts = ["A later", "A", "B later", "B", "retire", "erase"];
    const moves = [...["x", "y", "z"].flatMap((s) => texts.map((what) => `${s} ${what}`)), "build", "build1"];
    const wrong: string[] = [];
    for (const [name, steps] of KNOWN) {
      if ((await differs(name, steps.split(" > "))) !== false) wrong.push(`${name}: ${steps}`);
    }
    for (const name of ["shared", "shared, supersede", "shared, one dated", "aliases", "stance"]) {
      for (let checked = 0; checked < 40; ) {
        const steps = Array.from({ length: pick([3, 4, 5, 6, 7]) }, () => pick(moves));
        const found = steps.some((step) => step.endsWith("later")) ? await differs(name, steps) : null;
        if (found !== null) checked++;
        if (found) wrong.push(`${name}: ${steps.join(" > ")}`);
      }
    }
    expect(wrong).toEqual([]);
  },
  60_000,
);
