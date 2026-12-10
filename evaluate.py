"""Run the same questions against both live backends and compare to the CSV oracle."""
import json
import sys
import time

from app import app
from graph import extract

nodes, edges, _ = extract()
tests = [
    ("宿主邻域", "TRAPPIST-1 有哪些行星？", None,
     sum(host == "TRAPPIST-1" for _, host in edges["ORBITS"]), "host"),
    ("行星详情", "TOI-700 d 的轨道周期是多少？", None, 1, "planet"),
    ("追问", "它是怎么发现的？", {"label": "Planet", "entity": "TOI-700 d"}, 1, "planet"),
    ("联合计数", "2024 年用凌日法发现了多少颗行星？", None,
     sum(method == "Transit" and nodes["Planet"][planet]["year"] == 2024
         for planet, method in edges["DETECTED_BY"]), "method_year"),
    ("年份查询", "2016 年有哪些行星？", None,
     sum(item["year"] == 2016 for item in nodes["Planet"].values()), "year"),
    ("范围外", "2035 年发现了多少颗行星？", None, None, None),
    ("未知对象", "阿尔法虚构星球的轨道周期？", None, None, None),
]


def run(backends):
    data = {}
    with app.test_client() as client:
        for backend in backends:
            results = []
            for name, question, prev, expected, operation in tests:
                start = time.monotonic()
                response = client.post("/api/ask", json={
                    "backend": backend, "question": question, "previous": prev})
                body = response.get_json()
                passed = response.status_code == 200 and body.get("total") == expected
                passed = passed and (body.get("plan") or {}).get("op") == operation
                if operation == "planet" and passed:
                    row = body["evidence"][0]
                    passed = row["planet"] == "TOI-700 d" and row["period"] == nodes["Planet"]["TOI-700 d"]["period"]
                if name == "联合计数" and passed:
                    passed = body["plan"]["mode"] == "count"
                results.append({"case": name, "question": question, "passed": passed,
                                "expected": expected, "ms": round(1000 * (time.monotonic()-start)), **body})
                print(backend, name, passed, file=sys.stderr)
            data[backend] = results
    return data


if __name__ == "__main__":
    results = run(sys.argv[1:] or ["neo4j", "tugraph"])
    print(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if all(case["passed"] for cases in results.values() for case in cases) else 1)

