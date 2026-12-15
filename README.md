# 系外行星图谱问答 · TuGraph

[在线实验报告](https://qcld000.github.io/nasa-exoplanet-graphrag/) · [提交 PDF](report.pdf) · [NASA 数据来源](https://doi.org/10.26133/NEA13)

使用 TuGraph 构建并检索 NASA 系外行星属性图，提供中文问答、宿主邻域、发现方法与年份联合计数、行星详情、指代追问和证据子图。Qwen 参与查询类型判断与证据约束的回答生成。

## 数据

Planetary Systems Composite Parameters（PSCompPars）公开表，选取 2016–2024 年发现的 3,906 颗已确认行星。CSV 包含行星、宿主、发现方法、发现年份、设施，以及单位为天、地球半径、地球质量的三个可空参数。[数据快照](data/)记录了原始 CSV、下载查询、快照日期与 SHA-256。

## 运行

本机实测环境为 Windows、WSL2 Ubuntu、TuGraph 4.5.2 和 Python 3.10+。

1. 启动 TuGraph。可用 `docker compose up -d`，或按 [TuGraph 快速入门](https://tugraph-db.readthedocs.io/en/stable/3.quick-start/1.preparation.html) 配置原生实例。应用默认连接 `http://127.0.0.1:17070`。
2. 设置环境变量 `TUGRAPH_PASSWORD` 为目标实例的密码。可通过 `TUGRAPH_URL`、`TUGRAPH_USER`、`TUGRAPH_GRAPH` 覆盖连接地址、默认用户 `admin` 与默认图名 `astrograph`。首次导入需要建模与写入权限。脚本批量 upsert，并逐项比对库中点属性与边端点。
3. 启动 [llama.cpp b6500](https://github.com/ggml-org/llama.cpp/releases/tag/b6500) 和 [Qwen2.5-0.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)，例如 `llama-server -m MODEL.gguf --alias qwen-local --host 127.0.0.1 --port 18081 -c 4096`。兼容接口可通过 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_API_KEY` 配置。模型不可用时，页面仍显示图谱核验结果。
4. 安装依赖并执行以下命令，打开[本机问答页](http://127.0.0.1:18080/)。

```text
python -m pip install -r requirements.txt
python graph.py
python evaluate.py
python app.py
```

## 验证资料

- [全量导入核验](docs/tugraph-import.json) · [实库问答评估](docs/evaluation.json)
- [行星详情截图](docs/tugraph-planet-qa.png) · [宿主邻域截图](docs/tugraph-qa.png)

GitHub Pages 提供静态实验报告。问答应用连接本机 TuGraph 实例和模型服务。
