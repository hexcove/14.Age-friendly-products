# -*- coding: utf-8 -*-
"""从国家重点产业专利信息服务平台抓取前 30 条专利摘要，写入 01_专利。

默认复现页面上这一步：
  名称=适老化；二次检索 摘要=智能（命中 140 条）。
按页面默认顺序取前 30 条，每 20 条一个文件：
  专利_P_日期_01.txt（P0001–P0020）
  专利_P_日期_02.txt（P0021–P0030）

结果列表本身已包含题名、申请号、公开号、申请人、分类号、摘要，以及
PDF 链接信息，脚本直接从列表解析，不再逐个点开详情页。
"""
import argparse
import html
import re
import sys
import time
from datetime import date
from pathlib import Path

from playwright.sync_api import sync_playwright

HOME = "https://chinaip.cnipa.gov.cn/chinaip/index.html"
PDF_BASE = "http://pic.cnipr.com/pdfcn/"
SOURCE = "国家重点产业专利信息服务平台"


def norm_date(s):
    s = str(s or "").strip()
    m = re.match(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return s


def parse_item(item):
    title = html.unescape(item.locator('li[name="patti"]').get_attribute("title") or "").strip()
    t = item.inner_text()

    def lab(pat):
        m = re.search(pat, t)
        return m.group(1).strip() if m else ""

    pub_no = lab(r"公开[（(]公告[)）]号：\s*([A-Za-z0-9]+)")
    applicant = lab(r"申请[（(]专利权[)）]人：\s*([^\n]+)")
    app_date = norm_date(lab(r"申请日：\s*([^\n]+)"))
    pub_date = norm_date(lab(r"公开[（(]公告[)）]日：\s*([^\n]+)"))
    class_str = lab(r"分类号：\s*([^\n]+)")
    ipc = re.split(r"[;；]", class_str)[0].strip() if class_str else ""

    m = re.search(r"摘要[：:]\s*(.*)", t, re.S)
    abstract = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

    pdfval = ""
    inp = item.locator('input[name="tifPath"]')
    if inp.count():
        pdfval = inp.first.get_attribute("pdfvalue") or ""
    link = PDF_BASE + pdfval.split(",", 1)[0].strip() if pdfval else HOME

    return {
        "title": title,
        "pub_no": pub_no,
        "applicant": re.sub(r"[;；]\s*$", "", applicant).strip(),
        "app_date": app_date,
        "pub_date": pub_date,
        "ipc": ipc,
        "abstract": abstract or "无摘要",
        "link": link,
    }


def make_query_page(ctx, title_term, abstract_term):
    home = ctx.new_page()
    home.goto(HOME, wait_until="domcontentloaded", timeout=90000)
    home.wait_for_timeout(2500)
    home.select_option("#searchitem", "名称")
    home.fill("#presearchword", title_term)
    with ctx.expect_page(timeout=90000) as pi:
        home.click("#searchBtn")
    results = pi.value
    results.wait_for_load_state("domcontentloaded", timeout=90000)
    results.wait_for_selector('div.g_item', timeout=90000)
    results.select_option("#keywords", "摘要")
    results.fill("#keytexts", abstract_term)
    results.locator('form[name="filterSearch"] a.g_btn').click()
    results.wait_for_load_state("domcontentloaded", timeout=90000)
    results.wait_for_selector('div.g_item', timeout=90000)
    results.wait_for_timeout(1500)
    return results


def total_count(results):
    m = re.search(r"全部\s*(\d+)\s*件专利", results.inner_text("body"))
    return int(m.group(1)) if m else None


def goto_page(results, page_no):
    results.bring_to_front()
    links = results.locator("#pagination_top a").filter(has_text=re.compile(rf"^{page_no}$"))
    if links.count() == 0:
        links = results.locator("#pagination_top a.next")
    if links.count() == 0:
        raise RuntimeError(f"找不到第 {page_no} 页")
    links.first.click()
    for _ in range(20):
        results.wait_for_timeout(500)
        try:
            if results.input_value("#startPage") == str(page_no):
                break
        except Exception:
            pass
    results.wait_for_timeout(1500)
    results.wait_for_selector('div.g_item', timeout=60000)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--per-file", type=int, default=20)
    ap.add_argument("--title-term", default="适老化")
    ap.add_argument("--abstract-term", default="智能")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "01_专利"))
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    today = args.date
    date_compact = today.replace("-", "")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        ctx = browser.new_context(locale="zh-CN", viewport={"width": 1400, "height": 900})
        results = make_query_page(ctx, args.title_term, args.abstract_term)
        n_total = total_count(results)
        print(f"检索式：名称={args.title_term}；二次检索：摘要={args.abstract_term}")
        print(f"命中量：{n_total if n_total is not None else '未知'}；准备采集 {args.count} 条。", flush=True)

        records = []
        page_no = 1
        while len(records) < args.count:
            items = results.locator("div.g_item")
            n = items.count()
            for i in range(n):
                if len(records) >= args.count:
                    break
                rec = parse_item(items.nth(i))
                records.append(rec)
                print(f"  {len(records):02d}  {rec['pub_no']}  {rec['title'][:35]}", flush=True)
            if len(records) >= args.count:
                break
            page_no += 1
            goto_page(results, page_no)

        browser.close()

    for ci in range(0, len(records), args.per_file):
        chunk = records[ci:ci + args.per_file]
        file_seq = ci // args.per_file + 1
        target = out_dir / f"专利_P_{date_compact}_{file_seq:02d}.txt"
        if target.exists() and not args.force:
            print(f"已存在，未覆盖：{target.name}")
            continue
        blocks = []
        for j, rec in enumerate(chunk, start=ci + 1):
            blocks.append("\n".join([
                f"==== P{j:04d} ====",
                "【数据源】专利",
                f"【标题】{rec['title']}",
                f"【公开号】{rec['pub_no']}",
                f"【申请人】{rec['applicant']}",
                f"【申请日】{rec['app_date']}",
                f"【公开日】{rec['pub_date']}",
                f"【IPC】{rec['ipc']}",
                f"【来源】{SOURCE}",
                f"【链接】{rec['link']}",
                f"【采集日期】{today}",
                "【原文】",
                rec["abstract"],
            ]))
        target.write_text("\n".join(blocks) + "\n", encoding="utf-8")
        print(f"写出：{target.name}（{len(chunk)} 条）")

    print(f"完成：{len(records)} 条，目录 {out_dir}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
