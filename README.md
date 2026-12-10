# 系外行星图谱问答 · Neo4j × TuGraph

[在线实验报告](https://qcld000.github.io/nasa-exoplanet-graphrag/) · [提交 PDF](report.pdf) · [NASA 数据来源](https://doi.org/10.26133/NEA13)

同一份 NASA 快照导入 Neo4j 和 TuGraph。网页支持中文问答、宿主邻域检索、发现方法与年份联合计数、行星详情、指代追问和证据子图。模型参与查询输出类型判断和证据约束的回答生成，后端使用固定的 Cypher 模板。

## 数据

NASA Exoplanet Archive 的 Planetary Systems Composite Parameters（PSCompPars），筛选 2016–2024 年发现的确认行星。CSV 包含行星、宿主、发现方法、发现年份、设施，以及单位为天、地球半径、地球质量的三个可空参数。原始下载、ADQL、快照日期和 SHA-256 见 [data](data/)。

## 运行

环境为 Python 3.10+。本机实测采用 Windows、Java 21、WSL2 Ubuntu、Neo4j Community 5.26.34 和 TuGraph 4.5.2。可以使用随项目提供的容器配置启动干净实例，也可连接现有实例。

1. 安装 Python 依赖。创建隔离的 Neo4j 库与 TuGraph 图，确认服务监听下列端口。容器启动模板使用 `docker compose up -d`，需要先设置 Neo4j 密码，并给 TuGraph 使用对应镜像的初始化口令。原生安装参照 [Neo4j Windows](https://neo4j.com/docs/operations-manual/current/installation/windows/) 与 [TuGraph 快速入门](https://tugraph-db.readthedocs.io/en/stable/3.quick-start/1.preparation.html)。
2. 在启动应用的终端设置 `NEO4J_PASSWORD` 和 `TUGRAPH_PASSWORD`。连接默认值为 `bolt://127.0.0.1:17687`、`http://127.0.0.1:17070`。可设置 `NEO4J_URI`、`NEO4J_DATABASE`、`NEO4J_USER`、`TUGRAPH_URL`、`TUGRAPH_USER` 和 `TUGRAPH_GRAPH`。Neo4j 默认用户为 `neo4j`，TuGraph 默认用户为 `admin`、默认图名为 `astrograph`。
3. 用具有建模和写权限的账户执行两次导入。TuGraph 用 Schema 和批量 upsert，Neo4j 用唯一约束和 MERGE。脚本逐项对照库中点属性与边端点。
4. 启动 llama.cpp 兼容接口。实验复用 [llama.cpp b6500](https://github.com/ggml-org/llama.cpp/releases/tag/b6500) 与 [Qwen2.5-0.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)。用 GGUF 模型启动：`llama-server -m MODEL.gguf --alias qwen-local --host 127.0.0.1 --port 18081 -c 4096`。也可通过 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 配置兼容 Chat Completions 接口。
5. 打开 [本机网页](http://127.0.0.1:18080/)，选择后端并提问。模型不可用时，应用保留规则规划和直接证据结果。

```text
python -m pip install -r requirements.txt
python graph.py neo4j
python graph.py tugraph
python evaluate.py
python app.py
```

## 检查资料

- [Neo4j 导入核验](docs/neo4j-import.json) · [TuGraph 导入核验](docs/tugraph-import.json)
- [实测问答与逐题响应](docs/evaluation.json)
- [Neo4j 页面截图](docs/neo4j-qa.png) · [TuGraph 页面截图](docs/tugraph-qa.png)

本仓库的 GitHub Pages 承载静态报告。切换数据库和实时模型推理在本机应用完成。

