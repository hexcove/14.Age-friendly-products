# -*- coding: utf-8 -*-
"""由已清洗数据生成单文件交互知识图谱 HTML，直接运行：python 知识图谱实现代码.py"""
import csv
import io
import json
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent


def read_csv(name):
    """从已清洗数据.zip 中读取指定 CSV（zip 内中文文件名为 GBK 编码）。"""
    with zipfile.ZipFile(BASE / "已清洗数据.zip") as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            try:
                fn = i.filename.encode("cp437").decode("gbk")
            except (UnicodeEncodeError, UnicodeDecodeError):
                fn = i.filename
            if Path(fn).name == name:
                return list(csv.DictReader(io.StringIO(z.read(i).decode("utf-8-sig"))))
    raise FileNotFoundError(name)


# N：节点名列表（"类型:实体名"），下标即节点编号；E：[起点下标, 终点下标, 关系, 来源编号, 证据, 抽取方式]
nodes = read_csv("nodes.csv")
triples = read_csv("triples.csv")
N = [r["node_id"] for r in nodes]
idx = {v: i for i, v in enumerate(N)}
E = [[idx[r["head_type"] + ":" + r["head"]], idx[r["tail_type"] + ":" + r["tail"]],
      r["rel"], r["source_id"], r["evidence"], r["method"]] for r in triples]

# 内嵌 ECharts 库，保证生成的 HTML 可离线打开；缺失时从已有 HTML 中提取
p = BASE / "echarts.min.js"
echarts = p.read_text("utf-8") if p.exists() else (
    BASE / "适老化产品知识图谱.html").read_text("utf-8").split("<script>")[1].split("</script><script>const [N,E]=")[0]

TPL = r"""<!doctype html><meta charset=utf-8><title>适老化产品知识图谱</title><style>body{margin:0;background:#f4f8f6;color:#123746;font:16px/1.6 Microsoft YaHei}header{padding:18px 3%;background:#103947;color:white}input,select,button{font:inherit;padding:6px;border:1px solid #90b2af;border-radius:5px;max-width:36vw}button{cursor:pointer;background:white;color:#006e64}button:hover{background:#cff5eb}main{display:grid;grid-template-columns:62% 38%}aside,#plot{height:76vh;overflow:auto}aside{background:white;padding:0 22px}article{border-top:1px solid #cadbd9;padding:14px 0;overflow-wrap:anywhere}small{color:#546972}h3{overflow-wrap:anywhere}article button{white-space:normal;text-align:left;width:100%}</style><header><b>适老化产品知识图谱　</b>__STATS__　点击节点展开关联，滚轮缩放<br><input id=q placeholder="实体名称或编号，如 D0003"> <select id=sel></select> <button id=back>返回</button> <button id=home>跌倒风险</button> <button id=demo>起身辅助</button></header><main><div id=plot></div><aside id=info></aside></main><script>__ECHARTS__</script><script>
const [N,E]=__DATA__;
let chart=echarts.init(plot),hist=[],codes={},types=[...new Set(N.map(x=>x.split(':')[0]))],colors=['#247589','#AD4E29','#047766','#6352A4','#B6832E','#853F62','#166FAD','#347858','#6D6875','#1A6268','#5B6CB7','#BA5E54','#506575'];
E.forEach(([a,b,r,i])=>{if(i!='pain_solutions')codes[a]=i});
function filter(){sel.replaceChildren();N.forEach((v,i)=>{let s=(codes[i]||'')+' '+v;if(s.toLowerCase().includes(q.value.toLowerCase()))sel.add(new Option(s,i))})}
q.oninput=filter;filter();q.onkeydown=e=>{if(e.key=='Enter'&&sel.value)show(+sel.value)};sel.onchange=()=>show(+sel.value);back.onclick=()=>{if(hist.length>1){hist.pop();show(hist.pop())}};home.onclick=()=>show(N.indexOf('痛点:跌倒风险'));demo.onclick=()=>show(N.indexOf('功能:起身辅助'));
function show(k){hist.push(k);q.value='';filter();sel.value=k;info.replaceChildren();info.scrollTop=0;
let add=(el,t,v)=>{let a=document.createElement(t);a.textContent=v;el.append(a);return a};
add(info,'h3',(codes[k]||'')+' '+N[k]);let all=E.filter(e=>e[0]==k||e[1]==k),other=e=>e[0]==k?e[1]:e[0];add(info,'p',all.length+' 条关联。图中每次展示最多 12 条，橙色虚线为人工映射。词典命中需复核原句。');
let pages=add(info,'div','');for(let i=0;i<all.length;i+=12)add(pages,'button',String(1+i/12)).onclick=()=>draw(i);
function draw(start){while(pages.nextSibling)pages.nextSibling.remove();let sub=all.slice(start,start+12),ns=[...new Set(sub.map(other))];
for(let e of sub){let a=add(info,'article','');add(a,'b',e[2]+'　');add(a,'small',e[3]+'　'+({dict:'词典',manual:'人工映射',field:'字段'})[e[5]]);add(a,'button',N[other(e)]).onclick=()=>show(other(e));add(a,'small',e[4])}
chart.setOption({animation:false,series:[{type:'graph',layout:'none',roam:true,edgeSymbol:['none','arrow'],edgeSymbolSize:8,width:'59%',height:'64%',data:[k,...ns].map((i,j)=>{let a=2*Math.PI*(j-1)/ns.length,v=N[i].split(':')[1];return {id:String(i),name:N[i],x:j?Math.cos(a)*200:0,y:j?Math.sin(a)*200:0,symbolSize:j?19:35,itemStyle:{color:colors[types.indexOf(N[i].split(':')[0])]},label:{show:true,position:!j?'bottom':Math.cos(a)>.1?'right':Math.cos(a)<-.1?'left':Math.sin(a)>0?'bottom':'top',formatter:(codes[i]||N[i].split(':')[0])+'\n'+v.slice(0,9)+(v.length>9?'…':''),fontSize:14,lineHeight:19,color:'#103947'}}}),links:sub.map(([a,b,r,i])=>({source:String(a),target:String(b),lineStyle:{width:1.6,opacity:.85,color:i=='pain_solutions'?'#BC522A':'#81a6a5',type:i=='pain_solutions'?'dashed':'solid'},label:{show:true,formatter:r,color:'#354d58',backgroundColor:'#f4f8f6'}}))}]},true)}draw(0)}
chart.on('click',e=>{if(e.dataType=='node')show(+e.data.id)});window.onresize=()=>chart.resize();home.click()</script>
"""

# 替换模板占位符，写出单文件 HTML
html = (TPL.replace("__STATS__", f"{len(N):,} 个节点　{len(E):,} 条关系")
           .replace("__ECHARTS__", echarts)
           .replace("__DATA__", json.dumps([N, E], ensure_ascii=False)))
out = BASE / "适老化产品知识图谱.html"
out.write_text(html, encoding="utf-8")
print(f"已生成 {out.name}：{len(N):,} 个节点，{len(E):,} 条关系")
