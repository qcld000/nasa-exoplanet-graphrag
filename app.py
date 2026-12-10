"""Chinese graph Q&A with constrained Text2Cypher and evidence-grounded generation."""
import json
import os
import re
from urllib.parse import quote

import requests
from flask import Flask, jsonify, request

from graph import Graph, META, extract

app = Flask(__name__, static_folder="static", static_url_path="/static")
NODES, _, _ = extract()
ALIASES = {
    "凌日法": ("Method", "Transit"), "凌星法": ("Method", "Transit"),
    "径向速度法": ("Method", "Radial Velocity"), "径向速度": ("Method", "Radial Velocity"),
    "詹姆斯韦布": ("Facility", "James Webb Space Telescope"),
}
FIELDS = "p.name, h.name, m.name, f.name, p.year, p.period, p.radius, p.mass"
METHOD = "MATCH (m:Method {name: $entity})<-[:DETECTED_BY]-(p:Planet)"
OPS = {
    "planet": "MATCH (p:Planet {name: $entity})",
    "host": "MATCH (h:Host {name: $entity})<-[:ORBITS]-(p:Planet)",
    "method": METHOD,
    "facility": "MATCH (f:Facility {name: $entity})<-[:FOUND_AT]-(p:Planet)",
    "year": "MATCH (p:Planet) WHERE p.year = $year",
    "method_year": METHOD + " WHERE p.year = $year",
}
NEIGHBORS = (" WITH p ORDER BY p.name LIMIT 8"
             " MATCH (p)-[:ORBITS]->(h:Host) WITH p,h"
             " MATCH (p)-[:DETECTED_BY]->(m:Method) WITH p,h,m"
             " MATCH (p)-[:FOUND_AT]->(f:Facility)")
LABEL_OP = {"Planet": "planet", "Host": "host", "Method": "method", "Facility": "facility"}
EXAMPLES = ["TRAPPIST-1 有哪些行星？", "TOI-700 d 的轨道周期是多少？",
            "2024 年用凌日法发现了多少颗行星？"]


def llm(prompt, *, max_tokens):
    url = os.getenv("LLM_BASE_URL", "http://127.0.0.1:18081/v1").rstrip("/")
    key = os.getenv("LLM_API_KEY")
    response = requests.post(url + "/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": os.getenv("LLM_MODEL", "qwen-local"), "temperature": 0,
              "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]},
        timeout=45)
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"].strip()


def entity_in(question):
    names = [(name, label, name) for label, items in NODES.items() for name in items]
    names.extend((alias, *entity) for alias, entity in ALIASES.items())
    # Longest name wins so that a planet name supersedes its host prefix.
    for name, label, canonical in sorted(names, key=lambda x: -len(x[0])):
        if canonical in NODES[label] and re.search(
            r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", question, re.I
        ):
            return label, canonical
    return None, None


def plan(question, previous):
    label, entity = entity_in(question)
    if not entity and re.search(r"它|该行星|该恒星|这些行星|这个系统", question):
        if isinstance(previous, dict):
            label, entity = previous.get("label"), previous.get("entity")
            if not isinstance(label, str) or not isinstance(entity, str) or entity not in NODES.get(label, {}):
                label, entity = None, None
    years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", question)
    year = int(years[0]) if len(years) == 1 else None
    if len(years) > 1 or (year is not None and not 2016 <= year <= 2024):
        return None, "本系统一次查询一个发现年份，范围为 2016 至 2024 年。"
    if not entity and not year:
        return None, "请提供已收录的行星、宿主、发现方法、设施或 2016 至 2024 年内的发现年份。"
    if year is not None and label not in (None, "Method"):
        return None, "目前支持按年份单独查询，或者将年份与发现方法联合查询。"
    operation = "method_year" if year and label == "Method" else "year" if year else LABEL_OP[label]
    rule_count = bool(re.search("多少颗|几个|多少个|总数|数量|几颗|多少行星", question))
    mode = "count" if rule_count and operation != "planet" else "list"
    source = "规则"
    try:
        inferred = llm(f"Classify the requested graph query output. Reply with one word: COUNT for how many planets, "
                       f"LIST for planet details or names. ‘多少颗’ means COUNT; ‘周期是多少’ means LIST. "
                       f"Question: {json.dumps(question, ensure_ascii=False)}", max_tokens=12)
        inferred = inferred.strip(" .：:。\n").lower()
        if inferred in {"count", "list"} and not (operation == "planet" and inferred == "count"):
            mode, source = inferred, "Qwen 大模型"
    except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
        pass
    return {"op": operation, "label": label, "entity": entity,
            "year": year, "mode": mode, "planner": source}, None


def evidence(row, number):
    planet, host, method, facility, year, period, radius, mass = row
    return dict(id=f"E{number}", planet=planet, host=host, method=method, facility=facility,
                year=year, period=period, radius=radius, mass=mass,
                url="https://exoplanetarchive.ipac.caltech.edu/overview/" + quote(planet, safe=""))


def ask(backend, question, previous=None):
    selected, message = plan(question, previous)
    if not selected:
        return {"answer": message, "evidence": []}
    params = {}
    if selected["entity"]:
        params["entity"] = selected["entity"]
    if selected["year"]:
        params["year"] = selected["year"]
    match = OPS[selected["op"]]
    cypher = match + NEIGHBORS + f" RETURN {FIELDS} ORDER BY p.name"
    count_cypher = match + " RETURN count(p)"
    db = Graph(backend)
    try:
        total = db.run(count_cypher, **params)[0][0]
        rows = db.run(cypher, **params)
    finally:
        db.close()
    records = [evidence(row, i) for i, row in enumerate(rows, 1)]
    generated = False
    if not total:
        answer = "在这份 NASA 数据快照中没有匹配的行星记录。"
    elif selected["op"] == "planet":
        r = records[0]
        period = f'{r["period"]:.8g} 天' if r["period"] is not None else "档案未提供"
        answer = f'{r["planet"]} 围绕 {r["host"]} 运行，由 {r["facility"]} 于 {r["year"]} 年以 {r["method"]} 发现，轨道周期为 {period}。[E1]'
    elif selected["mode"] == "count":
        answer = f"按本次图检索条件，共找到 {total} 颗行星。[C1]"
    else:
        names = "、".join(f'{r["planet"]} [{r["id"]}]' for r in records)
        answer = f"共找到 {total} 颗行星 [C1]。展示按名称排序的 {len(records)} 颗：{names}。"
    ai_answer = None
    if records:
        first = records[0]
        if selected["op"] == "planet":
            if re.search("周期|period", question, re.I) and first["period"] is not None:
                required = (first["planet"], f'{first["period"]:.8g}', "天")
            else:
                required = (first["planet"], first["method"])
            facts = (f'{first["planet"]} 的轨道周期为 {required[1]} 天' if len(required) == 3
                     else f'{first["planet"]} 的发现方法是 {first["method"]}')
            reference = "[E1]"
        else:
            facts = f"符合查询条件的行星一共有 {total} 颗"
            required = (str(total), "颗")
            reference = "[C1]"

        try:
            candidate = llm("把这条图谱事实改写成一句简短的中文。复制英文名称、数字与单位，"
                            "仅输出答案句子，不补充其他事实。\n"
                            f"图谱事实：{facts}", max_tokens=80)
            numbers = set(re.findall(r"\d+(?:\.\d+)?", candidate))
            allowed = set(re.findall(r"\d+(?:\.\d+)?", facts))
            if (all(item in candidate for item in required) and numbers <= allowed
                    and "[" not in candidate and len(candidate) <= 180):
                ai_answer, generated = f"{candidate} {reference}", True
        except (requests.RequestException, KeyError, IndexError, ValueError, TypeError):
            pass
    return {"answer": answer, "ai_answer": ai_answer, "generated": generated,
            "plan": selected, "evidence": records, "cypher": cypher, "count_cypher": count_cypher,
            "params": params, "total": total, "snapshot": META["date"]}


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.post("/api/ask")
def api_ask():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="请发送 JSON 对象。"), 400
    question = body.get("question")
    backend = body.get("backend")
    if backend not in ("neo4j", "tugraph") or not isinstance(question, str) or not 1 <= len(question.strip()) <= 240:
        return jsonify(error="请选择数据库，并输入 1 至 240 字的问题。"), 400
    try:
        return jsonify(ask(backend, question.strip(), body.get("previous")))
    except Exception:
        app.logger.exception("Graph query failed on %s", backend)
        return jsonify(error="图数据库查询失败，请检查服务与导入状态。"), 502


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=18080)




