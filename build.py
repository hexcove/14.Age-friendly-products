"""用已有的节点与关系生成离线知识图谱。Python 3.9+，仅使用标准库。"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def read_table(name):
    # utf-8-sig 自动识别表头 BOM。保留证据句里的原始换行。
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))

def build_graph(nodes, triples):
    # 节点顺序决定浏览器中的整数编号，同名不同类型的实体分开保存。
    names = [row["node_id"] for row in nodes]
    index = {name: i for i, name in enumerate(names)}
    if len(index) != len(names):
        raise ValueError("存在重复 node_id")
    edges = []
    for line, row in enumerate(triples, 2):
        head = row["head_type"] + ":" + row["head"]
        tail = row["tail_type"] + ":" + row["tail"]
        if head not in index or tail not in index:
            raise ValueError(f"关系记录 {line} 找不到端点 {head} 或 {tail}")
        edges.append([index[head], index[tail], row["rel"], row["source_id"],
                      row["evidence"], row["method"]])
    return names, edges

def query_products(triples):
    # 每个条件取满足该条件的产品编号集合，然后逐步求交集。
    lookup = defaultdict(set)
    for row in triples:
        if row["head_type"] == "产品":
            lookup[row["rel"], row["tail"]].add(row["source_id"])
    conditions = [("适用场景", "卫生间"), ("面向人群", "行动不便者"),
                  ("具有功能", "扶手助力"), ("具有功能", "防滑"),
                  ("具有功能", "起身辅助")]
    candidates = None
    for condition in conditions:
        hits = lookup[condition]
        candidates = hits.copy() if candidates is None else candidates & hits
        print(condition[1], len(candidates))
    print("候选产品", sorted(candidates))

def main():
    nodes = read_table("nodes.csv")
    triples = read_table("triples.csv")
    names, edges = build_graph(nodes, triples)
    print("节点", len(names), "类型", len({r["type"] for r in nodes}))
    print("关系", len(edges), "种类", len({r["rel"] for r in triples}))
    print("来源", dict(Counter(r["method"] for r in triples)))
    query_products(triples)
    # 数据直接嵌入网页，转义小于号以免原文提前结束 script 标签。
    data = json.dumps([names, edges], ensure_ascii=False).replace("<", "\\u003c")
    def text(file):
        return (ROOT / file).read_bytes().decode("utf-8")
    html = (text("index.template.html").replace("@@LIB@@", text("echarts.min.js"))
            .replace("@@APP@@", text("graph.js")).replace("@@DATA@@", data))
    out = ROOT / "适老化产品知识图谱.html"
    out.write_bytes(html.encode("utf-8"))
    print(out)

if __name__ == "__main__":
    main()
