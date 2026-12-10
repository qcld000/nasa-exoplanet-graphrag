const get = (id) => document.getElementById(id);
let previous = null;

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function draw(row) {
  const graph = get("graph");
  graph.replaceChildren(element("div", "行星 · " + row.planet, "node"));
  for (const [edge, type, value] of [
    ["ORBITS", "宿主", row.host], ["DETECTED_BY", "发现方法", row.method],
    ["FOUND_AT", "发现设施", row.facility]
  ]) {
    graph.append(element("div", "↳ " + edge, "edge"), element("div", type + " · " + value, "node"));
  }
}

function display(data, backend) {
  get("result").hidden = false;
  get("origin").textContent = (backend === "neo4j" ? "Neo4j" : "TuGraph") +
    (data.plan ? "  ·  " + data.plan.planner + "规划  ·  快照 " + data.snapshot : "");
  get("answer").textContent = data.answer;
  get("ai-box").hidden = !data.ai_answer;
  get("ai").textContent = data.ai_answer || "";
  for (const id of ["graph-box", "evidence-box", "trace"]) get(id).hidden = !data.cypher;
  const list = get("evidence");
  list.replaceChildren();
  get("graph").replaceChildren();
  for (const row of data.evidence) {
    const card = element("div", "", "card");
    const select = element("button", "[" + row.id + "] " + row.planet);
    select.addEventListener("click", () => draw(row));
    const link = element("a", "打开 NASA 档案");
    link.href = row.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const number = (value, unit) => value === null ? "缺失" : value + " " + unit;
    card.append(select, element("p", row.year + " · " + row.method + " · " + row.host),
      element("p", "周期 " + number(row.period, "天") + " · 半径 " + number(row.radius, "地球半径") +
        " · 质量 " + number(row.mass, "地球质量")), link);
    list.append(card);
  }
  if (data.evidence.length) draw(data.evidence[0]);
  else get("graph").textContent = "暂无匹配子图。";
  get("cypher").textContent = data.cypher ? data.cypher + "\n\n[C1] " + data.count_cypher +
    "\n参数 " + JSON.stringify(data.params) + "\n总数 " + data.total : "";
  if (data.plan && data.plan.entity) previous = {entity: data.plan.entity, label: data.plan.label};
}

get("ask").addEventListener("submit", async (event) => {
  event.preventDefault();
  get("submit").disabled = true;
  get("result").hidden = true;
  get("status").textContent = "正在理解问题、检索图谱并组织证据…";
  const backend = get("backend").value;
  try {
    const response = await fetch("/api/ask", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question: get("question").value, backend, previous})});
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    display(data, backend);
    get("status").textContent = "查询完成";
  } catch (error) {
    get("status").textContent = error.message;
  } finally {
    get("submit").disabled = false;
  }
});

get("examples").addEventListener("click", (event) => {
  if (event.target.tagName !== "BUTTON") return;
  get("question").value = event.target.textContent;
  get("question").focus();
});
