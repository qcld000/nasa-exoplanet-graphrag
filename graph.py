"""CSV extraction, graph adapters, repeatable import and integrity checks."""
import csv
import hashlib
import json
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path

import requests
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parent
SCHEMA = {
    "Planet": {"name": "STRING", "year": "INT64", "period": "DOUBLE", "radius": "DOUBLE", "mass": "DOUBLE"},
    "Host": {"name": "STRING"},
    "Method": {"name": "STRING"},
    "Facility": {"name": "STRING"},
}
EDGES = {"ORBITS": "Host", "DETECTED_BY": "Method", "FOUND_AT": "Facility"}
META = json.loads((ROOT / "data/snapshot.json").read_text(encoding="utf-8"))


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).split())


def extract():
    path = ROOT / "data/pscomppars.csv"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == META["sha256"]
    nodes = {label: {} for label in SCHEMA}
    links = {edge: set() for edge in EDGES}
    stats = Counter()
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            stats["raw"] += 1
            planet, host, method, facility = [normalize(row[key]) for key in
                ("pl_name", "hostname", "discoverymethod", "disc_facility")]
            if not (planet and host and method and facility):
                stats["missing_required"] += 1
                continue
            if planet in nodes["Planet"]:
                raise ValueError(f"Duplicate planetary key: {planet}")
            year = int(row["disc_year"])
            assert 2016 <= year <= 2024
            props = {"name": planet, "year": year}
            for prop, key in {"period": "pl_orbper", "radius": "pl_rade", "mass": "pl_bmasse"}.items():
                if row[key]:
                    value = float(row[key])
                    assert math.isfinite(value) and value > 0, (planet, key, value)
                    props[prop] = value
                else:
                    stats["missing_" + prop] += 1
            nodes["Planet"][planet] = props
            for (edge, label), name in zip(EDGES.items(), (host, method, facility)):
                nodes[label][name] = {"name": name}
                links[edge].add((planet, name))
    return nodes, links, dict(stats)


def literal(value):
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {literal(item)}" for key, item in value.items()) + "}"
    if isinstance(value, (tuple, list)):
        return "[" + ", ".join(map(literal, value)) + "]"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class Graph:
    def __init__(self, backend):
        self.backend = backend
        if backend == "neo4j":
            self.driver = GraphDatabase.driver(
                os.getenv("NEO4J_URI", "bolt://127.0.0.1:17687"),
                auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
                connection_timeout=5,
            )
        elif backend == "tugraph":
            self.base = os.getenv("TUGRAPH_URL", "http://127.0.0.1:17070").rstrip("/")
            self.http = requests.Session()
            self.http.trust_env = False
            token = self.post("/login", {"user": os.getenv("TUGRAPH_USER", "admin"),
                                         "password": os.environ["TUGRAPH_PASSWORD"]})["jwt"]
            self.http.headers["Authorization"] = "Bearer " + token
            self.database = os.getenv("TUGRAPH_GRAPH", "astrograph")
        else:
            raise ValueError("Unknown backend")

    def post(self, path, payload):
        response = self.http.post(self.base + path, json=payload, timeout=30)
        if not response.ok:
            raise RuntimeError(f"TuGraph {response.status_code}: {response.text[:450]}")
        return response.json()

    def run(self, query, **params):
        if self.backend == "neo4j":
            with self.driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
                return [list(record.values()) for record in session.run(query, params)]
        script = re.sub(r"\$([a-z_]+)", lambda match: literal(params[match.group(1)]), query)
        return self.post("/cypher", {"graph": self.database, "script": script})["result"]

    def close(self):
        if self.backend == "neo4j":
            self.driver.close()
        else:
            self.http.close()


def init_schema(db):
    if db.backend == "neo4j":
        for label in SCHEMA:
            db.run(f"CREATE CONSTRAINT astro_{label} IF NOT EXISTS FOR (n:{label}) REQUIRE n.name IS UNIQUE")
        return
    database = db.database
    db.database = "default"
    try:
        existing = {row[0] for row in db.run("CALL dbms.graph.listGraphs()")}
        if database not in existing:
            db.run("CALL dbms.graph.createGraph($name, 'NASA exoplanets', 1)", name=database)
    finally:
        db.database = database
    seen = {row[0] for row in db.run("CALL db.vertexLabels()")}
    for label, fields in SCHEMA.items():
        if label not in seen:
            args = [literal(label), "'name'"]
            for key, dtype in fields.items():
                args.extend([literal(key), literal(dtype), "true" if key in {"period", "radius", "mass"} else "false"])
            db.run("CALL db.createVertexLabel(" + ", ".join(args) + ")")
    seen = {row[0] for row in db.run("CALL db.edgeLabels()")}
    for edge, label in EDGES.items():
        if edge not in seen:
            constraints = json.dumps([["Planet", label]])
            db.run(f"CALL db.createEdgeLabel({literal(edge)}, {literal(constraints)})")


def batches(items, size=150):
    items = list(items)
    for start in range(0, len(items), size):
        yield items[start:start+size]


def build(db):
    nodes, links, stats = extract()
    init_schema(db)
    for label, entries in nodes.items():
        if db.backend == "tugraph":
            for batch in batches(entries.values()):
                db.run("CALL db.upsertVertex($label, $rows)", label=label, rows=batch)
            continue
        groups = {}
        for item in entries.values():
            groups.setdefault(tuple(item), []).append(item)
        for keys, items in groups.items():
            values = ", ".join(f"{key}: row.{key}" for key in keys)
            for batch in batches(items):
                db.run(f"UNWIND $rows AS row MERGE (n:{label} {{name: row.name}})"
                       f" ON CREATE SET n = {{{values}}}", rows=batch)
    for edge, entries in links.items():
        for batch in batches(sorted(entries)):
            rows = [{"planet": planet, "target": target} for planet, target in batch]
            if db.backend == "tugraph":
                db.run("CALL db.upsertEdge($edge, $start, $end, $rows)", edge=edge,
                       start={"type": "Planet", "key": "planet"},
                       end={"type": EDGES[edge], "key": "target"}, rows=rows)
                continue
            db.run(f"UNWIND $rows AS row MATCH (p:Planet {{name: row.planet}}),"
                   f" (n:{EDGES[edge]} {{name: row.target}}) MERGE (p)-[:{edge}]->(n)", rows=rows)
    report = {"cleaning": stats, "nodes": {}, "relationships": {}}
    for label, entries in nodes.items():
        fields = list(SCHEMA[label])
        rows = db.run(f"MATCH (n:{label}) RETURN " + ", ".join(f"n.{key}" for key in fields))
        expected = {tuple(item.get(key) for key in fields) for item in entries.values()}
        if len(rows) != len(expected) or {tuple(row) for row in rows} != expected:
            raise ValueError(f"Node integrity mismatch for {label}")
        report["nodes"][label] = len(rows)
    for edge, entries in links.items():
        rows = db.run(f"MATCH (p:Planet)-[:{edge}]->(n:{EDGES[edge]}) RETURN p.name, n.name")
        if len(rows) != len(entries) or {tuple(row) for row in rows} != entries:
            raise ValueError(f"Edge integrity mismatch for {edge}")
        report["relationships"][edge] = len(rows)
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("neo4j", "tugraph"))
    args = parser.parse_args()
    db = Graph(args.backend)
    try:
        print(json.dumps(build(db), ensure_ascii=False, indent=2))
    finally:
        db.close()



