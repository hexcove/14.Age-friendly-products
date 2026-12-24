# -*- coding: utf-8 -*-
"""抓取“国家标准全文公开系统”里检索词=适老化的 18 项标准，
每项保存为一个 txt，放在本脚本同级的 02_标准/ 下。

用法：
    python 抓取国标18项.py
    python 抓取国标18项.py --limit 2        # 先试 2 条
    python 抓取国标18项.py --force          # 覆盖已存在的 txt

依赖：PyMuPDF（pip install pymupdf）；其余都是标准库。
"""
import argparse
import http.cookiejar
import re
import ssl
import sys
import time
import urllib.request
from datetime import date
from html import unescape
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        print("缺少 PyMuPDF。请先运行：pip install pymupdf")
        raise SystemExit(1)

BASE = "https://openstd.samr.gov.cn"
SEARCH_URL = (BASE + "/bzgk/std/std_list?p.p1=0&p.p90=circulation_date"
              "&p.p91=desc&p.p2=%E9%80%82%E8%80%81%E5%8C%96")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
TODAY = date.today().isoformat()
TYPE_MAP = {"强标": "强制性国家标准", "推标": "推荐性国家标准", "治标": "指导性技术文件"}


def new_opener():
    ctx = ssl.create_default_context()
    return urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def fetch(opener, url, referer=None):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with opener.open(req, timeout=90) as r:
        return r.read()


def clean_text(html):
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    html = re.sub(r"<[^>]+>", "\n", html)
    return [unescape(x).strip() for x in html.splitlines() if x.strip()]


def parse_list(html):
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        if "showInfo" not in tr:
            continue
        hc = re.findall(r"showInfo\('([0-9A-F]+)'\)", tr)
        if not hc:
            continue
        cells = [unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cells) < 9:
            continue
        out.append({
            "hcno": hc[0],
            "std_no": cells[1],
            "title": cells[4],
            "type": TYPE_MAP.get(cells[5], cells[5]),
            "status": cells[6],
            "pub": cells[7][:10],
            "imp": cells[8][:10],
        })
    return out


def get_items():
    items, seen = [], set()
    opener = new_opener()
    for page in range(1, 6):
        url = SEARCH_URL if page == 1 else SEARCH_URL + f"&page={page}"
        html = fetch(opener, url).decode("utf-8", "ignore")
        page_items = parse_list(html)
        new = [x for x in page_items if x["hcno"] not in seen]
        for x in new:
            seen.add(x["hcno"])
            items.append(x)
        if not new:
            break
        time.sleep(1)
    return items


def get_org(item):
    """从详情页抓“发布单位”。"""
    url = BASE + "/bzgk/std/newGbInfo?hcno=" + item["hcno"]
    html = fetch(new_opener(), url).decode("utf-8", "ignore")
    lines = clean_text(html)
    for i, line in enumerate(lines):
        if line.startswith("发布单位"):
            rest = line[len("发布单位"):].lstrip("：: ").strip()
            if rest:
                return rest
            for nxt in lines[i + 1:i + 4]:
                if nxt and not nxt.endswith("："):
                    return nxt
    return ""


def get_pdf(item, attempts=5):
    """下载 PDF。服务器会限流，返回 0 字节时等待后重试。"""
    delays = [0, 15, 30, 45, 60]
    for k in range(attempts):
        if delays[k]:
            time.sleep(delays[k])
        opener = new_opener()
        detail = BASE + "/bzgk/std/newGbInfo?hcno=" + item["hcno"]
        download = (BASE + "/bzgk/std/showGb?type=download&hcno="
                    + item["hcno"] + "&request_locale=zh")
        view = BASE + "/bzgk/std/viewGb?hcno=" + item["hcno"]
        try:
            fetch(opener, detail)
            fetch(opener, download, referer=detail)
            data = fetch(opener, view, referer=download)
        except Exception as e:
            data = b""
            print("    请求失败:", e)
        if data[:4] == b"%PDF":
            return data
        print(f"    第 {k + 1} 次没拿到 PDF（{len(data)} 字节），稍后重试……")
    return None


def pdf_text(data):
    doc = fitz.open(stream=data, filetype="pdf")
    pages = [p.get_text("text") for p in doc]
    return "\n".join(pages).replace("\r", "\n"), doc.page_count


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|]+', "_", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "02_标准"))
    ap.add_argument("--limit", type=int, default=0, help="只抓前 N 条，用于先试")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的 txt")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    empties = [p for p in out_dir.glob("标准*.txt") if p.stat().st_size == 0]
    if empties:
        print(f"提示：发现 {len(empties)} 个 0 字节的占位 txt，本脚本不会改动它们。")

    items = get_items()
    print(f"检索到 {len(items)} 项标准。")
    if args.limit:
        items = items[:args.limit]

    report = [f"国家标准抓取报告  {TODAY}",
              f"检索：{SEARCH_URL}", ""]
    ok = 0
    for i, item in enumerate(items, start=1):
        sid = f"S{i:03d}"
        filename = f"{sid}_{safe_name(item['std_no'])}_{safe_name(item['title'])}.txt"
        target = out_dir / filename
        print(f"[{i}/{len(items)}] {sid} {item['std_no']} {item['title']}")
        if target.exists() and not args.force:
            print("    已存在，跳过（加 --force 覆盖）")
            report.append(f"{sid} | {item['std_no']} | {item['title']} | {item['status']} | 已存在，跳过")
            continue

        pdf = get_pdf(item)
        if not pdf:
            print("    失败：重试后仍没有拿到 PDF")
            report.append(f"{sid} | {item['std_no']} | {item['title']} | {item['status']} | 失败：无PDF")
            continue

        try:
            text, pages = pdf_text(pdf)
        except Exception as e:
            print("    PDF 解析失败:", e)
            report.append(f"{sid} | {item['std_no']} | {item['title']} | {item['status']} | PDF解析失败")
            continue

        if len(text.strip()) < 100:
            print("    注意：提取到的文字很少，PDF 可能是图片版")
            report.append(f"{sid} | {item['std_no']} | {item['title']} | {item['status']} | 文字过少({len(text)})")

        org = ""
        try:
            org = get_org(item)
        except Exception:
            pass

        detail_url = BASE + "/bzgk/std/newGbInfo?hcno=" + item["hcno"]
        content = "\n".join([
            f"==== {sid} ====",
            "【数据源】标准",
            f"【标准号】{item['std_no']}",
            f"【标准名称】{item['title']}",
            f"【标准类型】{item['type']}",
            f"【标准状态】{item['status']}",
            f"【发布机构】{org}",
            f"【发布日期】{item['pub']}",
            f"【实施日期】{item['imp']}",
            "【来源】国家标准全文公开系统",
            f"【链接】{detail_url}",
            f"【采集日期】{TODAY}",
            "【原文】",
            text.strip(),
            "",
        ])
        target.write_text(content, encoding="utf-8")
        ok += 1
        print(f"    已保存：{filename}（{pages} 页，{len(text)} 字）")
        report.append(f"{sid} | {item['std_no']} | {item['title']} | {item['status']} | {pages}页/{len(text)}字 | {filename}")
        time.sleep(5)

    report.append("")
    report.append(f"完成：成功 {ok} / {len(items)}")
    (out_dir / "_抓取报告.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("完成。报告：", out_dir / "_抓取报告.txt")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
