# -*- coding: utf-8 -*-
"""把 CNKI 导出的文献题录拆成“一篇一个 txt”。

前置步骤（在 CNKI 网页上做一次）：
  1. 勾选你要的 20 篇；
  2. 导出与分析 -> 导出文献 -> 自定义；
  3. 勾上：题名、作者、来源、发表时间、关键词、摘要、网址/DOI、文献类型/数据库；
  4. 点“导出”得到 .xls（或复制到剪贴板后存成 .txt/.csv）；
  5. 把文件放进 03_文献/ 文件夹。

然后运行：
    python 整理CNKI文献.py
    python 整理CNKI文献.py --input "路径\\导出文件.xls"
    python 整理CNKI文献.py --limit 20 --force

依赖：pandas；.xls 若是伪装的 HTML 依赖 lxml（本机已装）。
"""
import argparse
import csv
import re
import sys
from datetime import date
from html import unescape
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent
OUT_DEFAULT = BASE / "03_文献"
TODAY = date.today().isoformat()

TITLE = "title"
SYNONYMS = {
    TITLE: {"题名", "篇名", "标题", "中文题名", "title"},
    "authors": {"作者", "author", "authors", "第一作者"},
    "year": {"年份", "发表时间", "出版年", "年", "year", "发表年份", "出版日期", "日期", "pubtime"},
    "source": {"来源", "期刊", "来源期刊", "刊名", "文献来源", "source", "期刊名称"},
    "keywords": {"关键词", "关键字", "keywords", "keyword"},
    "abstract": {"摘要", "中文摘要", "abstract", "summary"},
    "url": {"网址", "链接", "url", "地址", "doi"},
    "type": {"文献类型", "数据库", "类型", "documenttype", "文献类型标识", "来源库", "srcdatabase"},
}


def norm(s):
    s = str(s or "")
    s = re.sub(r"[\s\*:：（）()\[\]【】/\\-]", "", s)
    return s.lower()


def field_of(cell):
    n = norm(cell)
    if not n:
        return None
    for field, names in SYNONYMS.items():
        if n in {norm(x) for x in names}:
            return field
    # CNKI 的表头常是 "Title-题名" / "SrcDatabase-来源库" 这种中英双写
    for part in re.split(r"[-–—－]", str(cell or "")):
        pn = norm(part)
        if not pn:
            continue
        for field, names in SYNONYMS.items():
            if pn in {norm(x) for x in names}:
                return field
    return None


def read_frames(path):
    suffix = path.suffix.lower()
    frames = []
    if suffix in (".xlsx", ".xlsm"):
        excel = pd.ExcelFile(path)
        for sh in excel.sheet_names:
            frames.append(pd.read_excel(excel, sheet_name=sh, header=None, dtype=str))
        return frames

    if suffix == ".xls":
        # 先按真正的 Excel 试；CNKI 的 .xls 经常其实是 HTML
        try:
            excel = pd.ExcelFile(path)
            for sh in excel.sheet_names:
                frames.append(pd.read_excel(excel, sheet_name=sh, header=None, dtype=str))
            if frames:
                return frames
        except Exception:
            pass
        try:
            tables = pd.read_html(str(path), header=None)
            if tables:
                return tables
        except Exception:
            pass
        raise RuntimeError(
            "读不了这个 .xls。可以：① 在 CNKI 里用“复制到剪贴板”，粘到 txt 再存成 .txt；"
            "② 或装 xlrd 后重试（pip install xlrd）；③ 把扩展名改成 .xlsx 试一下。")

    if suffix in (".csv", ".txt", ".tsv"):
        for sep in ("\t", ",", ";", "|"):
            try:
                df = pd.read_csv(path, sep=sep, header=None, dtype=str,
                                 keep_default_na=False, engine="python")
                if df.shape[1] >= 2:
                    frames.append(df)
                    break
            except Exception:
                continue
        if frames:
            return frames
        raise RuntimeError("这个文本文件里没有识别出表格。请用 CNKI 的“导出 xls”再试。")

    raise RuntimeError("不支持的文件类型：" + suffix)


def prepare(df):
    rows = df.fillna("").astype(str).values.tolist()
    cols = [str(c) for c in df.columns]
    if sum(1 for c in cols if field_of(c)) >= 2:
        return cols, rows

    best, best_i = 0, -1
    for i, row in enumerate(rows):
        n = sum(1 for c in row if field_of(c))
        if n > best:
            best, best_i = n, i
    if best >= 2:
        return [str(c) for c in rows[best_i]], rows[best_i + 1:]
    return None, None


def cell(row, mapping, field):
    for idx in mapping.get(field, []):
        if idx < len(row):
            v = str(row[idx]).strip()
            if v and v.lower() != "nan":
                return v
    return ""


def clean_abstract(s):
    s = str(s or "").replace("\r", "\n")
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = unescape(s)
    s = re.sub(r"[ \t\u3000]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def map_type(v):
    v = str(v or "").strip()
    if not v:
        return ""
    if any(k in v for k in ("学位", "硕士", "博士")):
        return "学位论文"
    if "会议" in v:
        return "会议论文"
    if "期刊" in v:
        return "期刊论文"
    if "报纸" in v:
        return "报纸"
    if "图书" in v or "专著" in v:
        return "图书"
    return v


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(s))
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s[:80]


def extract_records(frames):
    records = []
    for df in frames:
        header, rows = prepare(df)
        if not header:
            continue
        mapping = {}
        for i, name in enumerate(header):
            f = field_of(name)
            if f:
                mapping.setdefault(f, []).append(i)
        if TITLE not in mapping:
            continue
        for row in rows:
            title = cell(row, mapping, TITLE)
            if not title:
                continue
            # 有些导出表会在中间重复出现一行表头（Title-题名 / Author-作者……），跳过
            if field_of(title) is not None:
                continue
            rec = {
                "title": title,
                "authors": cell(row, mapping, "authors"),
                "year": cell(row, mapping, "year"),
                "source": cell(row, mapping, "source"),
                "keywords": cell(row, mapping, "keywords"),
                "abstract": clean_abstract(cell(row, mapping, "abstract")),
                "url": cell(row, mapping, "url"),
                "type": map_type(cell(row, mapping, "type")),
            }
            m = re.search(r"(19|20)\d{2}", rec["year"])
            rec["year"] = m.group(0) if m else ""
            records.append(rec)
    return records


def find_input(out_dir):
    cands = []
    for p in out_dir.iterdir():
        if p.is_file() and p.suffix.lower() in (".xls", ".xlsx", ".xlsm", ".csv", ".txt", ".tsv"):
            if p.name.startswith(("记录模板", "示例_", "L", "_", "整理CNKI")):
                continue
            cands.append(p)
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="")
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.input:
        files = [Path(args.input)]
    else:
        files = find_input(out_dir)
    if not files:
        print("没有找到 CNKI 导出文件。请先把导出的 .xls/.xlsx/.txt 放进：")
        print(" ", out_dir)
        print("然后在 CNKI 结果页用：导出与分析 -> 导出文献 -> 自定义（勾题名/作者/摘要等）-> 导出。")
        return
    if len(files) > 1 and not args.input:
        print("发现多个可能的导出文件，请用 --input 指定一个：")
        for f in files:
            print(" ", f)
        return

    src = files[0]
    print("读取：", src)
    frames = read_frames(src)
    records = extract_records(frames)

    seen, uniq = set(), []
    for r in records:
        key = re.sub(r"\s+", "", r["title"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    total = len(uniq)
    if args.limit and total > args.limit:
        uniq = uniq[:args.limit]
        print(f"导出共 {total} 条，按 --limit {args.limit} 取前 {args.limit} 条。")
    if total < 20:
        print(f"注意：导出里只有 {total} 条，不足 20 条。")
    if not uniq:
        print("没有解析到文献记录。请确认导出文件包含“题名/摘要”等列，或在 CNKI 用自定义导出。")
        return

    examples = list(out_dir.glob("示例_*.txt"))
    if examples:
        print("提醒：文件夹里还有示例文件，示例里的 L 编号会和本次重复；建议归档或删除。")

    report = [f"CNKI 文献整理报告  {TODAY}", f"输入：{src.name}", ""]
    made = 0
    for i, rec in enumerate(uniq, start=args.start):
        lid = f"L{i:04d}"
        fn = f"{lid}_{safe_name(rec['title'])}.txt"
        target = out_dir / fn
        if target.exists() and not args.force:
            print("已存在，跳过：", fn)
            continue
        link = rec["url"]
        if link and link.startswith("10."):
            link = "https://doi.org/" + link
        content = "\n".join([
            f"==== {lid} ====",
            "【数据源】文献",
            f"【题名】{rec['title']}",
            f"【作者】{rec['authors']}",
            f"【年份】{rec['year']}",
            f"【来源期刊或会议】{rec['source']}",
            f"【文献类型】{rec['type']}",
            f"【关键词】{rec['keywords']}",
            f"【链接或DOI】{link}",
            f"【采集日期】{TODAY}",
            "【摘要】",
            rec["abstract"],
            "",
        ])
        target.write_text(content, encoding="utf-8")
        made += 1
        print(f"{lid}  {rec['title'][:40]}  摘要 {len(rec['abstract'])} 字")
        report.append(
            f"{lid} | {rec['title']} | {rec['authors']} | {rec['year']} | "
            f"{rec['source']} | 摘要{len(rec['abstract'])}字 | {fn}")

    report.append("")
    report.append(f"处理 {len(uniq)} 条，写出 {made} 个文件。")
    (out_dir / "_CNKI整理报告.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("完成，报告：", out_dir / "_CNKI整理报告.txt")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
