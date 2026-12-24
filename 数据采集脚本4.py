# -*- coding: utf-8 -*-
"""从苏宁易购移动端抓取 80 条适老化产品信息，写入 04_产品说明。

当前环境京东/天猫/苏宁PC 商品详情需登录，说明书之家搜索关闭，SMZDM 产品页触发 WAF；
苏宁移动端商品页可直接访问。本脚本使用苏宁搜索+移动端商品页。
"""
import argparse
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from lxml import html as lhtml

UA_PC = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
UA_MOBILE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"

# 8 个手工采集手册品类。苏宁部分专有品类直搜量少，按手册“换关键词”的规则用相近词补。
CATS = [
    {
        "cat": "适老扶手",
        "queries": ["老人扶手", "安全扶手", "扶手 卫生间"],
        "include": ["扶手", "拉杆", "栏杆"],
        "exclude": ["消防", "逃生", "登山", "车载"],
        "audience": "老年人; 行动不便者",
        "scene": "卫生间; 浴室",
    },
    {
        "cat": "智能药盒",
        "queries": ["智能药盒", "定时药盒", "提醒药盒", "智能提醒药盒", "电子药盒", "老人药盒"],
        "include": ["药盒", "提醒器"],
        "exclude": ["收纳柜", "收纳箱", "药箱"],
        "audience": "老年人; 需长期服药者",
        "scene": "居家",
    },
    {
        "cat": "跌倒报警器",
        "queries": ["老人呼叫器", "紧急呼叫器", "呼叫器", "老人求助", "跌倒监测"],
        "include": ["呼叫", "求助", "跌倒", "报警"],
        "exclude": ["烟感", "燃气", "防火", "消防", "门铃", "防盗", "监控", "摄像头", "逃生", "家电"],
        "audience": "独居老人; 老年人",
        "scene": "卧室; 卫生间",
    },
    {
        "cat": "老人手机",
        "queries": ["老人手机", "老年手机", "大字手机"],
        "include": ["老人", "老年", "大字"],
        "exclude": ["儿童", "学生"],
        "audience": "老年人",
        "scene": "日常通讯",
    },
    {
        "cat": "护理床",
        "queries": ["护理床", "老人护理床", "电动护理床"],
        "include": ["护理床"],
        "exclude": ["防褥疮床垫"],
        "audience": "半失能老人; 失能老人",
        "scene": "卧室",
    },
    {
        "cat": "助行器",
        "queries": ["助行器", "老人助行器", "助行架", "四脚拐杖"],
        "include": ["助行", "拐"],
        "exclude": ["消防", "逃生", "登山", "车载"],
        "audience": "行动不便老人",
        "scene": "室内; 室外",
    },
    {
        "cat": "防走失手环",
        "queries": ["定位手环", "防走失手环", "老人定位手表"],
        "include": ["手环", "手表", "定位"],
        "exclude": ["儿童", "学生", "运动手环"],
        "audience": "独居老人; 认知障碍老人",
        "scene": "居家; 外出",
    },
    {
        "cat": "适老马桶",
        "queries": ["智能马桶", "老人马桶", "适老马桶"],
        "include": ["马桶", "坐便"],
        "exclude": ["马桶刷", "马桶盖"],
        "audience": "老年人; 行动不便者",
        "scene": "卫生间",
    },
]

BRANDS = [
    ("九牧", ["九牧", "JOMOO"]), ("箭牌", ["箭牌", "ARROW"]),
    ("恒洁", ["恒洁", "HEGII"]), ("科勒", ["科勒", "KOHLER"]),
    ("东陶", ["东陶", "TOTO"]), ("松下", ["松下", "Panasonic"]),
    ("太力", ["太力", "TAILI"]), ("鱼跃", ["鱼跃", "yuwell"]),
    ("可孚", ["可孚", "cofoe"]), ("守护宝", ["守护宝"]),
    ("飞利浦", ["飞利浦", "PHILIPS"]), ("华为", ["华为", "HUAWEI"]),
    ("小米", ["小米", "Xiaomi", "Redmi"]), ("美的", ["美的", "Midea"]),
    ("中兴", ["中兴", "ZTE"]), ("诺基亚", ["诺基亚", "NOKIA"]),
    ("天语", ["天语", "K-Touch", "K-TOUCH"]), ("金立", ["金立"]),
    ("茶花", ["茶花", "CHAHUA"]), ("权夫人", ["权夫人"]),
    ("家柏饰", ["家柏饰", "CORATED"]), ("美帮汇", ["美帮汇"]),
    ("爱路达", ["爱路达"]), ("伊洛源", ["伊洛源"]),
    ("乐活旅行", ["乐活旅行"]), ("松永", ["松永"]),
    ("迈德斯特", ["迈德斯特"]), ("康神", ["康神"]),
    ("世道", ["世道"]), ("互邦", ["互邦"]),
    ("海曼", ["海曼"]), ("来邦", ["来邦", "Lonbon"]),
    ("爱牵挂", ["爱牵挂"]), ("凌防", ["凌防", "LFang"]),
    ("惠达", ["惠达", "HUIDA"]), ("邦云", ["邦云", "NOJO"]),
    ("希箭", ["希箭"]), ("小鲸洗", ["小鲸洗"]),
    ("智米", ["智米"]), ("云米", ["云米"]),
    ("QOTOT", ["QOTOT"]), ("ZQZQ", ["ZQZQ"]),
]


def norm(s):
    return re.sub(r"\s+", " ", (s or "").replace("\u3000", " ")).strip()


def get(url, ua, retries=2):
    req = urllib.request.Request(url, headers={
        "User-Agent": ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "identity",
        "Referer": "https://www.suning.com/",
    })
    last = None
    for k in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=35) as r:
                raw = r.read()
                return raw.decode("utf-8", "ignore")
        except Exception as e:
            last = e
            time.sleep(1.0 + k)
    raise last


def search_products(term):
    url = "https://search.suning.com/" + urllib.parse.quote(term) + "/"
    d = get(url, UA_PC)
    doc = lhtml.fromstring(d)
    found = {}
    for a in doc.xpath('//a[contains(@href,"product.suning.com/")]'):
        h = re.sub(r"#.*$", "", a.get("href") or "")
        t = norm(a.text_content())
        if t and len(t) > 4 and h not in found:
            found[h] = html.unescape(t)
    return found


def mobile_url(h):
    if h.startswith("//"):
        return "https://m.suning.com/product/" + h.split("product.suning.com/", 1)[1]
    if "product.suning.com/" in h:
        return "https://m.suning.com/product/" + h.split("product.suning.com/", 1)[1]
    return h


def brand_of(title):
    low = title.lower()
    for brand, variants in BRANDS:
        if any(v.lower() in low for v in variants):
            return brand
    # 常见“品牌(英文)”开头
    m = re.match(r"^([\u4e00-\u9fff]{2,8})[（(]", title)
    if m:
        return m.group(1)
    return "未获取"


def candidate_products(spec):
    out = {}
    for q in spec["queries"]:
        try:
            items = search_products(q)
        except Exception as e:
            print("  搜索失败", q, repr(e)[:120], flush=True)
            continue
        for h, t in items.items():
            if any(k in t for k in spec["include"]) and not any(k in t for k in spec["exclude"]):
                out.setdefault(h, t)
        if len(out) >= 20:
            break
    return out


def detail(url, fallback_title):
    d = get(url, UA_MOBILE)
    doc = lhtml.fromstring(d)
    title = norm(doc.xpath("string(//title)"))
    title = re.sub(r"【价格.*$", "", title).strip()
    text = norm(doc.text_content())
    # price：商品页首个人民币金额
    prices = re.findall(r"[¥￥]\s*([0-9]+(?:\.[0-9]+)?)", text)
    price = prices[0] if prices else "未获取"
    # 商品卖点：商品标题后的下一行非导航文本
    lines = [norm(x) for x in doc.text_content().splitlines() if norm(x)]
    selling = ""
    key = fallback_title[:18]
    for i, line in enumerate(lines):
        if key and key in line:
            for cand in lines[i + 1:i + 6]:
                if any(cand.startswith(x) for x in ["开通", "¥", "￥", "已选", "颜色", "型号", "购买", "保障", "立即", "加入", "送至", "评价", "商品编码", "店铺"]):
                    continue
                if len(cand) >= 8:
                    selling = cand
                    break
            if selling:
                break
    original = fallback_title
    if selling and norm(selling) != norm(fallback_title):
        original += "\n" + selling
    return {
        "title": fallback_title,
        "brand": brand_of(fallback_title),
        "price": price,
        "selling": selling,
        "original": original,
        "url": url,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "04_产品说明"))
    ap.add_argument("--date", default="2026-12-14")
    ap.add_argument("--target", type=int, default=80)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    records = []
    for spec in CATS:
        print("==", spec["cat"], flush=True)
        cands = candidate_products(spec)
        print("  候选", len(cands), flush=True)
        got = 0
        seen_titles = set()
        for h, t in cands.items():
            if got >= 10:
                break
            if t in seen_titles:
                continue
            try:
                rec = detail(mobile_url(h), t)
            except Exception as e:
                print("  详情失败", t[:40], repr(e)[:100], flush=True)
                continue
            if not rec["title"]:
                continue
            seen_titles.add(t)
            rec["category"] = spec["cat"]
            rec["audience"] = spec["audience"]
            rec["scene"] = spec["scene"]
            records.append(rec)
            got += 1
            print(f"  {got:02d} {rec['title'][:55]} | {rec['price']}", flush=True)
            time.sleep(0.2)
        if got < 10:
            print("  !! 只有", got, "条", flush=True)
        if len(records) >= args.target:
            break

    # 若总数不足，后续从其他品类补；正常情况下按 8×10
    records = records[:args.target]
    print("总记录", len(records), flush=True)

    for i, rec in enumerate(records, start=1):
        idx = i
        block = "\n".join([
            f"==== D{idx:04d} ====",
            "【数据源】产品说明",
            f"【产品名称】{rec['title']}",
            f"【品牌】{rec['brand']}",
            f"【品类】{rec['category']}",
            f"【价格】{rec['price']}",
            f"【适用人群】{rec['audience']}",
            f"【使用场景】{rec['scene']}",
            "【来源】苏宁易购",
            f"【链接】{rec['url']}",
            f"【采集日期】{args.date}",
            "【原文】",
            rec["original"],
            "",
        ])
        file_seq = (i - 1) // 20 + 1
        path = out / f"产品_D_{args.date.replace('-', '')}_{file_seq:02d}.txt"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(block + "\n")
        print(f"写出 D{idx:04d} {rec['category']} | {rec['title'][:45]}", flush=True)

    (out / "_抓取候选数据.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print("完成")


if __name__ == "__main__":
    main()
