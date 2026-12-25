#!/usr/bin/env python3
"""
静态页面生成器
从 resources.json 生成：
  - public/n/{token}/index.html    — 每个节点一个静态页面
  - public/sitemap.xml             — 站点地图
  - public/robots.txt              — 爬虫规则
  - public/ai.txt                  — AI 爬虫友好
  - 404.html                       — GitHub Pages SPA fallback

用法：python3 generate_static.py
"""
import json
import os
import re
import time
from html import escape

DOMAIN = "https://hyphen.ycc77.cn"
ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")

# ========== Markdown 渲染（Python 版） ==========
def render_md(md):
    """简单 markdown → HTML"""
    if not md:
        return ""
    s = escape(md)
    # 行内粗体
    s = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', s)
    # 行内链接
    s = re.sub(r'\[([^\]]+)\]\((https?://[^)]+)\)', r'<a href="\2" target="_blank" rel="noopener" class="md-link">\1</a>', s)

    lines = s.split('\n')
    out = []
    in_list = False
    in_quote = False
    list_items = []
    quote_lines = []
    in_pipe_table = False
    pipe_header = None
    pipe_rows = []

    def flush_list():
        nonlocal in_list, list_items
        if list_items:
            out.append('<ul class="md-list">' + ''.join(list_items) + '</ul>')
            list_items = []
        in_list = False

    def flush_quote():
        nonlocal in_quote, quote_lines
        if quote_lines:
            out.append('<blockquote class="md-quote">' + '<br>'.join(quote_lines) + '</blockquote>')
            quote_lines = []
        in_quote = False

    def flush_pipe_table():
        nonlocal in_pipe_table, pipe_header, pipe_rows
        if pipe_header:
            html = '<table class="md-table"><thead><tr>'
            for c in pipe_header:
                html += f'<th>{c.strip()}</th>'
            html += '</tr></thead><tbody>'
            for row in pipe_rows:
                html += '<tr>'
                for c in row:
                    html += f'<td>{c.strip()}</td>'
                html += '</tr>'
            html += '</tbody></table>'
            out.append(html)
        pipe_header = None
        pipe_rows = []
        in_pipe_table = False

    for line in lines:
        trimmed = line.strip()
        # HTML table
        table_m = re.match(r'^<table[\s\S]*?</table>$', trimmed)
        if table_m:
            flush_list()
            flush_quote()
            flush_pipe_table()
            out.append(render_html_table(trimmed))
            continue
        # 分隔线
        if re.match(r'^---+$', trimmed):
            flush_list()
            flush_quote()
            flush_pipe_table()
            out.append('<hr class="md-hr">')
            continue
        # 标题
        h = re.match(r'^(#{1,4})\s+(.+)', trimmed)
        if h:
            flush_list()
            flush_quote()
            flush_pipe_table()
            level = len(h.group(1))
            out.append(f'<h{level} class="md-h{level}">{h.group(2)}</h{level}>')
            continue
        # Pipe table
        if re.match(r'^\|.*\|$', trimmed):
            cells = [c.strip() for c in trimmed.strip('|').split('|')]
            if re.match(r'^[\s:\-|]+$', trimmed):
                if pipe_header:
                    continue
                continue
            if not in_pipe_table:
                flush_list()
                flush_quote()
                in_pipe_table = True
                pipe_header = cells
            else:
                pipe_rows.append(cells)
            continue
        elif in_pipe_table:
            flush_pipe_table()
        # 无序列表
        li = re.match(r'^[-*]\s+(.+)', trimmed)
        if li:
            flush_quote()
            flush_pipe_table()
            if not in_list:
                in_list = True
            list_items.append(f'<li>{li.group(1)}</li>')
            continue
        # 有序列表
        oli = re.match(r'^\d+\.\s+(.+)', trimmed)
        if oli:
            flush_quote()
            flush_pipe_table()
            if not in_list:
                in_list = True
            list_items.append(f'<li>{oli.group(1)}</li>')
            continue
        # 引用
        q = re.match(r'^>\s*(.+)', trimmed)
        if q:
            flush_list()
            flush_pipe_table()
            if not in_quote:
                in_quote = True
            quote_lines.append(q.group(1))
            continue
        # 空行
        if trimmed == '':
            flush_list()
            flush_quote()
            flush_pipe_table()
            continue
        # 普通段落
        flush_list()
        flush_quote()
        flush_pipe_table()
        out.append(f'<p class="md-p">{trimmed}</p>')

    flush_list()
    flush_quote()
    flush_pipe_table()
    return '\n'.join(out)


def render_html_table(html):
    """解析飞书导出的 HTML table"""
    html = html.replace('src="', 'src="')
    thead = re.search(r'<thead>([\s\S]*?)</thead>', html, re.I)
    tbody = re.search(r'<tbody>([\s\S]*?)</tbody>', html, re.I)
    out = '<table class="md-table">'
    if thead:
        ths = re.findall(r'<th[^>]*>([\s\S]*?)</th>', thead.group(1), re.I)
        out += '<thead><tr>'
        for t in ths:
            out += f'<th>{clean_cell(t)}</th>'
        out += '</tr></thead>'
    if tbody:
        trs = re.findall(r'<tr[^>]*>([\s\S]*?)</tr>', tbody.group(1), re.I)
        out += '<tbody>'
        for tr in trs:
            tds = re.findall(r'<td[^>]*>([\s\S]*?)</td>', tr, re.I)
            out += '<tr>'
            for td in tds:
                out += f'<td>{clean_cell(td)}</td>'
            out += '</tr>'
        out += '</tbody>'
    out += '</table>'
    return out


def clean_cell(raw):
    text = raw.strip()
    text = re.sub(r'<img[^>]*>', '<span class="md-img-placeholder">📷</span>', text, flags=re.I)
    text = re.sub(r'<b>([\s\S]*?)</b>', r'<strong>\1</strong>', text, flags=re.I)
    text = re.sub(r'<br\s*/?>', '<br>', text, flags=re.I)
    text = re.sub(r'\svertical-align="[^"]*"', '', text, flags=re.I)
    return text


# ========== HTML 模板 ==========
PAGE_TEMPLATE = '''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · 壹条杠</title>
<meta name="description" content="{description}">
<meta name="theme-color" content="#F2EDE3">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{canonical}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' fill='%23F2EDE3'/%3E%3Crect x='12' y='18' width='40' height='6' fill='%23B24E33'/%3E%3Crect x='12' y='30' width='17' height='6' fill='%2335312A'/%3E%3Crect x='35' y='30' width='17' height='6' fill='%2335312A'/%3E%3Crect x='12' y='42' width='17' height='6' fill='%2335312A'/%3E%3Crect x='35' y='42' width='17' height='6' fill='%2335312A'/%3E%3C/svg%3E">

<!-- Open Graph -->
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{canonical}">
<meta property="og:site_name" content="壹条杠数字资产分享中心">
<meta property="og:locale" content="zh_CN">
<meta property="og:image" content="{domain}/og-image.svg">
<meta property="og:image:type" content="image/svg+xml">
<meta property="og:image:width" content="64">
<meta property="og:image:height" content="64">

<!-- Twitter Card -->
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{domain}/og-image.svg">

<!-- JSON-LD -->
<script type="application/ld+json">{jsonld_raw}</script>

<style>
*,*::before,*::after{{box-sizing:border-box}}
:root{{
  --bg:#F2EDE3;--surface:#FFFFFF;--ink:#35312A;--ink-soft:#6B655B;--ink-faint:#A9A397;
  --border:rgba(53,49,42,.1);--accent:#B24E33;--accent-soft:rgba(178,78,51,.08);
  --accent-ink:#8A3A24;--mono:'IBM Plex Mono',ui-monospace,Menlo,monospace;
  --serif:'Noto Serif SC','Source Han Serif SC',serif;--sans:'Space Grotesk',system-ui,sans-serif;
}}
html,body{{margin:0;padding:0;background:var(--bg);color:var(--ink);font-family:var(--sans);line-height:1.7;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:860px;margin:0 auto;padding:32px 24px 80px}}
.top{{padding:16px 28px;border-bottom:1px solid var(--border);background:var(--surface);position:sticky;top:0;z-index:10}}
.top-inner{{max-width:860px;margin:0 auto;display:flex;align-items:center;justify-content:space-between}}
.brand{{display:flex;align-items:center;gap:10px}}
.brand-name{{font-family:var(--serif);font-weight:700;font-size:18px;letter-spacing:.02em;color:var(--ink)}}
.brand a{{color:inherit;text-decoration:none}}
.back{{font-family:var(--mono);font-size:12px;color:var(--ink-faint);text-decoration:none}}
.back:hover{{color:var(--accent)}}
.breadcrumb{{font-family:var(--mono);font-size:12px;color:var(--ink-faint);margin-bottom:20px;flex-wrap:wrap;display:flex;gap:4px}}
.breadcrumb a{{color:var(--ink-faint);text-decoration:none}}
.breadcrumb a:hover{{color:var(--accent)}}
.breadcrumb .sep{{color:var(--ink-faint);opacity:.5}}
.h1{{font-family:var(--serif);font-weight:700;font-size:32px;margin:0 0 8px;line-height:1.3}}
.meta{{font-family:var(--mono);font-size:12px;color:var(--ink-faint);margin-bottom:24px;display:flex;gap:12px;flex-wrap:wrap}}
.meta a{{color:var(--ink-faint);text-decoration:none}}
.meta a:hover{{color:var(--accent)}}
.pill{{display:inline-block;padding:2px 10px;background:var(--accent-soft);color:var(--accent);border-radius:4px;font-size:11px;font-family:var(--mono)}}

/* Markdown */
.md-content{{font-size:15px;line-height:1.8;color:var(--ink)}}
.md-content .md-h1{{font-family:var(--serif);font-weight:700;font-size:26px;margin:24px 0 12px}}
.md-content .md-h2{{font-family:var(--serif);font-weight:700;font-size:20px;margin:20px 0 10px;color:var(--accent)}}
.md-content .md-h3{{font-family:var(--serif);font-weight:700;font-size:16px;margin:16px 0 8px}}
.md-content .md-p{{margin:0 0 12px}}
.md-content .md-list{{padding-left:24px;margin:0 0 14px}}
.md-content .md-list li{{margin-bottom:4px}}
.md-content .md-quote{{margin:12px 0;padding:12px 18px;border-left:3px solid var(--accent);background:rgba(178,78,51,.06);color:var(--ink-soft);font-size:14px}}
.md-content .md-hr{{border:none;border-top:1px dashed var(--border);margin:20px 0}}
.md-content .md-link{{color:var(--accent);text-decoration:none;border-bottom:1px dashed var(--accent)}}
.md-content .md-link:hover{{color:var(--accent-ink);border-color:var(--accent-ink)}}
.md-content strong{{color:var(--accent-ink)}}
.md-content .md-table{{width:100%;border-collapse:collapse;margin:14px 0;font-size:13px;background:var(--surface);display:block;overflow-x:auto}}
.md-content .md-table th{{background:var(--bg);font-weight:600;text-align:left;padding:10px 14px;border:1px solid var(--border);font-family:var(--mono);font-size:12px}}
.md-content .md-table td{{padding:9px 14px;border:1px solid var(--border);vertical-align:top}}
.md-content .md-table tbody tr:nth-child(even) td{{background:rgba(53,49,42,.02)}}
.md-content .md-table tbody tr:hover td{{background:rgba(178,78,51,.04)}}
.md-content .md-img-placeholder{{display:inline-block;padding:2px 6px;background:var(--bg);border-radius:4px;font-size:11px;color:var(--ink-faint);font-family:var(--mono)}}

/* 子分类列表 */
.cat-list{{margin:0 0 24px}}
.cat-list li{{list-style:none;padding:12px 16px;border:1px solid var(--border);border-radius:8px;margin-bottom:8px;background:var(--surface)}}
.cat-list li a{{color:var(--ink);text-decoration:none;display:flex;align-items:center;justify-content:space-between}}
.cat-list li a:hover{{color:var(--accent)}}
.cat-list .count{{font-family:var(--mono);font-size:11px;color:var(--ink-faint)}}

/* 叶子 docx 列表 */
.doc-list{{margin:0 0 24px}}
.doc-list li{{list-style:none;padding:10px 16px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px}}
.doc-list li a{{color:var(--ink);text-decoration:none;flex:1}}
.doc-list li a:hover{{color:var(--accent)}}
.doc-list .ext{{font-family:var(--mono);font-size:10px;color:var(--ink-faint);text-transform:uppercase;background:var(--bg);padding:2px 6px;border-radius:3px}}

.section{{margin:24px 0}}
.section-title{{font-family:var(--mono);font-size:11px;color:var(--ink-faint);text-transform:uppercase;letter-spacing:.1em;margin-bottom:12px}}

.footer{{margin-top:48px;padding-top:24px;border-top:1px solid var(--border);font-family:var(--mono);font-size:11px;color:var(--ink-faint);text-align:center}}
.footer a{{color:var(--ink-faint);text-decoration:none}}
.footer a:hover{{color:var(--accent)}}

@media (max-width:600px){{
  .wrap{{padding:20px 16px 60px}}
  .h1{{font-size:24px}}
}}
</style>
</head>
<body>

<div class="top">
  <div class="top-inner">
    <div class="brand"><a href="{domain}/" class="brand-name">壹条杠</a></div>
    <a href="{domain}/" class="back">← 返回首页</a>
  </div>
</div>

<div class="wrap">
  <nav class="breadcrumb">{breadcrumb}</nav>

  <h1 class="h1">{title}</h1>

  <div class="meta">
    <span class="pill">{doc_count} 份数字资产</span>
    <span>{l1_title}</span>
    <a href="{feishu_url}" target="_blank" rel="noopener">在飞书知识库中查看 →</a>
  </div>

  {body}

  <div class="footer">
    <div>壹条杠数字资产分享中心 · {domain}</div>
    <div style="margin-top:6px">资源来自互联网 · 如有广告请勿相信</div>
  </div>
</div>

</body>
</html>
'''


def truncate_desc(text, max_len=160):
    """从 markdown 内容或标题生成描述"""
    if not text:
        return "壹条杠数字资产分享中心"
    # 去 markdown 标记
    t = re.sub(r'[#*`>\-_|\[\]()]', '', text)
    t = re.sub(r'\n+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    if len(t) > max_len:
        return t[:max_len] + '…'
    return t


def build_breadcrumb(ancestors, current):
    """生成面包屑"""
    parts = [f'<a href="{DOMAIN}/">首页</a>']
    for a in ancestors:
        url = f"{DOMAIN}/n/{a['node_token']}"
        parts.append(f'<a href="{url}">{escape(a["title"])}</a>')
    parts.append(f'<span>{escape(current["title"])}</span>')
    return ' <span class="sep">›</span> '.join(parts)


def build_jsonld(node, ancestors):
    """生成 JSON-LD 结构化数据"""
    breadcrumb_list = [{"@type": "ListItem", "position": 1, "name": "首页", "item": DOMAIN + "/"}]
    pos = 2
    for a in ancestors:
        breadcrumb_list.append({
            "@type": "ListItem", "position": pos,
            "name": a['title'], "item": f"{DOMAIN}/n/{a['node_token']}"
        })
        pos += 1
    breadcrumb_list.append({
        "@type": "ListItem", "position": pos,
        "name": node['title'], "item": f"{DOMAIN}/n/{node['node_token']}"
    })

    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": node['title'],
        "url": f"{DOMAIN}/n/{node['node_token']}",
        "breadcrumb": {"@type": "BreadcrumbList", "itemListElement": breadcrumb_list},
        "isPartOf": {"@type": "WebSite", "name": "壹条杠数字资产分享中心", "url": DOMAIN}
    }
    return json.dumps(ld, ensure_ascii=False)


# ========== Python 版 SPA 渲染 ==========
def count_docs_py(node):
    """Python 版 countDocs：递归统计节点 doc_count"""
    if 'doc_count' in node:
        return node['doc_count']
    c = 0
    for child in node.get('children', []):
        if child.get('node_type') == 'origin' and child.get('obj_type') == 'docx':
            c += 1
        c += count_docs_py(child)
    return c


def render_tree_node_py(node, active_token, depth=0):
    """Python 版 renderTreeNode — 与 index.html JS 版标记保持一致"""
    has_children = bool(node.get('children'))
    doc_count = count_docs_py(node)
    toggle_icon = '▶' if has_children else ''
    token = node['node_token']
    active_class = ' active' if token == active_token else ''
    toggle_cls = 'toggle' if has_children else 'toggle leaf'

    html = f'''<li class="node">
  <div class="node-row{active_class}" data-token="{token}">
    <span class="{toggle_cls}">{toggle_icon}</span>
    <span class="icon"></span>
    <span class="node-title">{escape(node["title"])}</span>
    <span class="node-count">{doc_count}</span>
  </div>'''

    if has_children:
        html += f'<ul class="children" data-parent="{token}">'
        for child in node['children']:
            html += render_tree_node_py(child, active_token, depth + 1)
        html += '</ul>'

    html += '</li>'
    return html


def render_tree_py(tree, active_token):
    """Python 版 renderTree"""
    return ''.join(render_tree_node_py(n, active_token) for n in tree)


def count_cats_py(nodes):
    """Python 版 countCats：统计有子节点的分类数"""
    c = 0
    for n in nodes:
        if n.get('children'):
            c += 1 + count_cats_py(n['children'])
    return c


def build_breadcrumb_py(ancestors, current):
    """和 build_breadcrumb 一样但用 SPA 格式"""
    parts = [f'<a href="{DOMAIN}/">首页</a>']
    for a in ancestors:
        parts.append(f'<a href="{DOMAIN}/n/{a["node_token"]}/">{escape(a["title"])}</a>')
    parts.append(f'<span>{escape(current["title"])}</span>')
    return ' › '.join(parts)


def render_content_py(node, ancestors, tree):
    """Python 版 selectNode — 渲染右侧内容区域"""
    # 找孩子
    children = node.get('children', [])
    child_docs = [c for c in children if c.get('node_type') == 'origin' and c.get('obj_type') == 'docx']
    child_cats = [c for c in children if c.get('node_type') != 'origin' or c.get('has_child')]
    self_has_content = bool(node.get('content'))
    inline_docs = [d for d in child_docs if d.get('content')]
    link_docs = [d for d in child_docs if not d.get('content')]
    doc_count = count_docs_py(node)

    breadcrumb = build_breadcrumb_py(ancestors, node)

    parts = []
    parts.append(f'''<nav class="breadcrumb">{breadcrumb}</nav>
<div class="node-header">
  <h1 class="node-title-lg">{escape(node["title"])}</h1>
  <div class="node-meta">
    <span class="pill">{doc_count} 份数字资产</span>
    {'' if self_has_content or not child_cats else f'<span class="pill">{len(child_cats)} 个子分类</span>'}
    {f'<span class="pill">{len(children)} 个子节点</span>' if children else ''}
  </div>
  <a class="node-link" href="{node.get("url","")}" target="_blank" rel="noopener">在飞书知识库中查看 →</a>
</div>''')

    if self_has_content:
        parts.append(f'<div class="inline-block" style="margin-bottom:0;padding:0;border:none;background:none"><div class="md-content">{render_md(node["content"])}</div></div>')

    if not self_has_content and child_cats:
        items = ''.join(f'<li class="cat-item" style="cursor:pointer" data-token="{c["node_token"]}"><span class="doc-icon" style="background:#35312A"></span><a href="javascript:void(0)">{escape(c["title"])} <span style="color:#A9A397;font-size:11px;font-family:var(--mono);margin-left:6px">({count_docs_py(c)})</span></a><span class="doc-arrow">▶</span></li>' for c in child_cats)
        parts.append(f'<div class="section-title">子分类 · {len(child_cats)}</div><ul class="doc-list">{items}</ul>')

    if not self_has_content and inline_docs:
        parts.append(''.join(f'<div class="inline-block"><div class="section-title">{escape(d["title"])}</div><div class="md-content">{render_md(d["content"])}</div><div class="inline-meta"><a href="{d.get("url","")}" target="_blank" rel="noopener" class="inline-more">在飞书中查看原文 →</a></div></div>' for d in inline_docs))

    if not self_has_content and link_docs:
        items = ''.join(f'<li><span class="doc-icon"></span><a href="{d.get("url","")}" target="_blank" rel="noopener">{escape(d["title"])}</a><span class="doc-arrow">↗</span></li>' for d in link_docs)
        parts.append(f'<div class="section-title">资源文档 · {len(link_docs)}</div><ul class="doc-list">{items}</ul>')

    if not self_has_content and not child_docs and not child_cats:
        parts.append('<div class="empty-state"><div class="big">∅</div>这个分类下暂时没有资源<br>可以去投稿分享，或在飞书中查看介绍</div>')

    return '\n'.join(parts)


def generate_node_html(node, ancestors, index_html, tree, total=0):
    """为单个节点生成完整 HTML — 用 index.html 当模板，预渲染 DOM"""
    token = node['node_token']
    url = f"{DOMAIN}/n/{token}"

    # 描述
    desc_text = node.get('content') or node.get('title', '')
    description = truncate_desc(desc_text)

    # JSON-LD
    jsonld = build_jsonld(node, ancestors)

    # 预渲染内容
    tree_html = render_tree_py(tree, token)
    content_html = render_content_py(node, ancestors, tree)

    # 预加载 state（SPA 启动时直接用，跳过 fetch）
    preload_state = json.dumps(
        {"treeData": tree, "preselectToken": token, "total_resources": total},
        ensure_ascii=False
    )

    # 在模板里做替换
    html = index_html

    # 1. 更新 title
    new_title = f'<title>{escape(node["title"])} · 壹条杠</title>'
    html = re.sub(r'<title>.*?</title>', lambda _: new_title, html)

    # 2. 更新 description
    new_desc = f'<meta name="description" content="{escape(description)}"'
    html = re.sub(r'<meta name="description" content="[^"]*"', lambda _: new_desc, html)

    # 3. 更新 OG
    new_og_title = f'<meta property="og:title" content="{escape(node["title"])}"'
    html = re.sub(r'<meta property="og:title" content="[^"]*"', lambda _: new_og_title, html)
    new_og_desc = f'<meta property="og:description" content="{escape(description)}"'
    html = re.sub(r'<meta property="og:description" content="[^"]*"', lambda _: new_og_desc, html)
    new_og_url = f'<meta property="og:url" content="{url}"'
    html = re.sub(r'<meta property="og:url" content="[^"]*"', lambda _: new_og_url, html)

    # 4. 更新 Twitter
    new_tw_title = f'<meta name="twitter:title" content="{escape(node["title"])}"'
    html = re.sub(r'<meta name="twitter:title" content="[^"]*"', lambda _: new_tw_title, html)
    new_tw_desc = f'<meta name="twitter:description" content="{escape(description)}"'
    html = re.sub(r'<meta name="twitter:description" content="[^"]*"', lambda _: new_tw_desc, html)

    # 5. 更新 canonical
    if '<link rel="canonical"' in html:
        html = re.sub(r'<link rel="canonical"[^>]*>', lambda _: f'<link rel="canonical" href="{url}">', html)
    else:
        html = html.replace('</head>', f'<link rel="canonical" href="{url}">\n</head>')

    # 6. 注入预加载 state + JSON-LD 到 head
    inject = f'''<script>window.__PRELOADED_STATE__ = {preload_state};</script>
<script type="application/ld+json">{jsonld}</script>
'''
    html = html.replace('</head>', inject + '</head>')

    # 7. 预渲染分类树（兼容新旧两种占位写法）
    html = html.replace(
        '<ul class="tree tree-root" id="treeRoot"><!-- JS 注入 --></ul>',
        f'<ul class="tree tree-root" id="treeRoot">{tree_html}</ul>'
    )
    html = html.replace(
        '<ul id="treeRoot"></ul>',
        f'<ul id="treeRoot">{tree_html}</ul>'
    )

    # 8. 预渲染右侧内容（兼容新旧两种占位写法）
    html = re.sub(
        r'<section class="content" id="contentArea">\s*<!-- JS 注入 -->\s*</section>',
        lambda _: f'<section class="content" id="contentArea">{content_html}</section>',
        html, count=1
    )
    html = html.replace(
        '<div id="contentArea"></div>',
        f'<div id="contentArea">{content_html}</div>'
    )

    # 9. 把 resources.json / changelog.json 路径改成相对的（n/xxx/ 在下一级）
    html = html.replace(
        "const TREE_DATA_URL = 'public/resources.json'",
        "const TREE_DATA_URL = '../../public/resources.json'"
    )
    html = html.replace(
        "const CHANGELOG_DATA_URL = 'public/changelog.json'",
        "const CHANGELOG_DATA_URL = '../../public/changelog.json'"
    )

    # 10. 注入 hydrate script（让 SPA JS 检测到预加载就跳过 fetch）
    hydrate_script = '''
<script>
// Hydrate：如果有预加载 state，跳过 fetch + 首次 render
(function(){
  if (window.__PRELOADED_STATE__) {
    const s = window.__PRELOADED_STATE__;
    // 覆盖 fetch：让 SPA 的 fetch 拿到预加载数据
    const _origFetch = window.fetch;
    window.fetch = function(url) {
      if (typeof url === 'string' && url.includes('resources.json')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            category_tree: s.treeData,
            total_resources: s.total_resources || 0,
            generated_at: ''
          })
        });
      }
      return _origFetch.apply(this, arguments);
    };
  }
})();
</script>
'''
    html = html.replace('<script>', hydrate_script + '<script>', 1)

    # 11. 预渲染侧栏统计数字（爬虫 / 无 JS 也能看到真实数字）
    html = html.replace('<strong id="totalCount">—</strong>', f'<strong id="totalCount">{total}</strong>')
    html = html.replace('<strong id="catCount">—</strong>', f'<strong id="catCount">{count_cats_py(tree)}</strong>')

    return html


# ========== 更新日志页 ==========
def render_changelog_py(entries, total=0):
    """Python 版 renderChangelogHtml"""
    parts = [f'''<nav class="breadcrumb"><a href="{DOMAIN}/">首页</a> <span class="sep">›</span> <span>更新日志</span></nav>
<div class="node-header">
  <h1 class="node-title-lg">更新日志</h1>
  <div class="node-meta"><span class="pill">共 {len(entries)} 条记录</span></div>
</div>''']
    if not entries:
        parts.append('<div class="empty-state"><div class="big">∅</div>暂无更新记录，下次同步开始记录</div>')
        return '\n'.join(parts)

    for e in entries:
        before = e.get('total_before', 0)
        after = e.get('total_after', 0)
        diff = after - before
        diff_str = f'+{diff}' if diff >= 0 else str(diff)
        items = []
        for a in e.get('added', []):
            items.append(
                f'<li class="cl-item add"><span class="cl-tag">+ 新增</span>'
                f'<a class="cl-title" href="/n/{a["node_token"]}/">{escape(a.get("title", ""))}</a>'
                f'<span class="cl-path">{escape(a.get("path", ""))}</span></li>'
            )
        for r in e.get('removed', []):
            items.append(
                f'<li class="cl-item del"><span class="cl-tag">− 删除</span>'
                f'<span class="cl-title">{escape(r.get("title", ""))}</span>'
                f'<span class="cl-path">{escape(r.get("path", ""))}</span></li>'
            )
        parts.append(f'''<div class="cl-entry">
  <div class="cl-head"><span class="cl-date">{escape(e.get("date", ""))}</span><span class="cl-delta">{before} → {after} <b>{diff_str}</b></span></div>
  <ul class="cl-items">{''.join(items)}</ul>
</div>''')
    return '\n'.join(parts)


def generate_changelog_html(index_html, tree, entries, total=0):
    """生成 /changelog/ 静态页 — 用 index.html 当模板，预渲染内容"""
    url = f"{DOMAIN}/changelog/"
    title = "数字资产更新日志 · 壹条杠"
    description = "壹条杠数字资产分享中心更新日志：记录数字资产的新增与删除。"

    jsonld = json.dumps({
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": "更新日志",
        "description": description,
        "url": url,
        "breadcrumb": {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "首页", "item": DOMAIN + "/"},
                {"@type": "ListItem", "position": 2, "name": "更新日志", "item": url},
            ]
        },
        "isPartOf": {"@type": "WebSite", "name": "壹条杠数字资产分享中心", "url": DOMAIN}
    }, ensure_ascii=False)

    tree_html = render_tree_py(tree, None)
    content_html = render_changelog_py(entries, total)

    preload_state = json.dumps(
        {"treeData": tree, "total_resources": total, "changelog": {"entries": entries}},
        ensure_ascii=False
    )

    html = index_html

    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{title}</title>', html)
    html = re.sub(r'<meta name="description" content="[^"]*"',
                  lambda _: f'<meta name="description" content="{escape(description)}"', html)
    html = re.sub(r'<meta property="og:title" content="[^"]*"',
                  lambda _: f'<meta property="og:title" content="{title}"', html)
    html = re.sub(r'<meta property="og:description" content="[^"]*"',
                  lambda _: f'<meta property="og:description" content="{escape(description)}"', html)
    html = re.sub(r'<meta property="og:url" content="[^"]*"',
                  lambda _: f'<meta property="og:url" content="{url}"', html)
    html = re.sub(r'<meta name="twitter:title" content="[^"]*"',
                  lambda _: f'<meta name="twitter:title" content="{title}"', html)
    html = re.sub(r'<meta name="twitter:description" content="[^"]*"',
                  lambda _: f'<meta name="twitter:description" content="{escape(description)}"', html)

    if '<link rel="canonical"' in html:
        html = re.sub(r'<link rel="canonical"[^>]*>', lambda _: f'<link rel="canonical" href="{url}">', html)
    else:
        html = html.replace('</head>', f'<link rel="canonical" href="{url}">\n</head>')

    inject = f'''<script>window.__PRELOADED_STATE__ = {preload_state};</script>
<script type="application/ld+json">{jsonld}</script>
'''
    html = html.replace('</head>', inject + '</head>')

    html = html.replace(
        '<ul class="tree tree-root" id="treeRoot"><!-- JS 注入 --></ul>',
        f'<ul class="tree tree-root" id="treeRoot">{tree_html}</ul>'
    )
    html = html.replace(
        '<ul id="treeRoot"></ul>',
        f'<ul id="treeRoot">{tree_html}</ul>'
    )
    html = re.sub(
        r'<section class="content" id="contentArea">\s*<!-- JS 注入 -->\s*</section>',
        lambda _: f'<section class="content" id="contentArea">{content_html}</section>',
        html, count=1
    )
    html = html.replace(
        '<div id="contentArea"></div>',
        f'<div id="contentArea">{content_html}</div>'
    )
    html = html.replace(
        "const TREE_DATA_URL = 'public/resources.json'",
        "const TREE_DATA_URL = '../../public/resources.json'"
    )
    html = html.replace(
        "const CHANGELOG_DATA_URL = 'public/changelog.json'",
        "const CHANGELOG_DATA_URL = '../../public/changelog.json'"
    )

    hydrate_script = '''
<script>
// Hydrate：如果有预加载 state，跳过 fetch + 首次 render
(function(){
  if (window.__PRELOADED_STATE__) {
    const s = window.__PRELOADED_STATE__;
    const _origFetch = window.fetch;
    window.fetch = function(url) {
      if (typeof url === 'string' && url.includes('resources.json')) {
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve({
            category_tree: s.treeData,
            total_resources: s.total_resources || 0,
            generated_at: ''
          })
        });
      }
      return _origFetch.apply(this, arguments);
    };
  }
})();
</script>
'''
    html = html.replace('<script>', hydrate_script + '<script>', 1)

    # 预渲染侧栏统计数字
    html = html.replace('<strong id="totalCount">—</strong>', f'<strong id="totalCount">{total}</strong>')
    html = html.replace('<strong id="catCount">—</strong>', f'<strong id="catCount">{count_cats_py(tree)}</strong>')

    return html


# ========== 主流程 ==========
def main():
    # 读 resources.json
    rj = os.path.join(PUBLIC, 'resources.json')
    if not os.path.exists(rj):
        print('❌ resources.json 不存在，请先运行飞书同步脚本')
        return 1
    with open(rj, 'r', encoding='utf-8') as f:
        data = json.load(f)

    tree = data['category_tree']
    total = data['total_resources']
    gen_time = data.get('generated_at', time.strftime('%Y-%m-%d %H:%M:%S'))

    print(f'📊 读取 resources.json: {total} 份资源, 生成时间 {gen_time}')

    # 读 index.html 当模板
    index_html_path = os.path.join(ROOT, 'index.html')
    with open(index_html_path, 'r', encoding='utf-8') as f:
        index_html = f.read()
    print('📄 读取 index.html 当模板')

    # 清理旧文件（静态页面放根目录 n/，不是 public/n/）
    n_dir = os.path.join(ROOT, 'n')
    if os.path.exists(n_dir):
        import shutil
        shutil.rmtree(n_dir)
    os.makedirs(n_dir, exist_ok=True)

    # 遍历所有节点，生成 HTML
    all_nodes = []  # [(node, ancestors)]

    def walk(nodes, ancestors):
        for node in nodes:
            all_nodes.append((node, ancestors[:]))
            if node.get('children'):
                walk(node['children'], ancestors + [node])

    walk(tree, [])
    print(f'🔄 遍历节点中: {len(all_nodes)} 个节点')

    generated = 0
    errors = 0
    for node, ancestors in all_nodes:
        token = node['node_token']
        # 生成 HTML
        html = generate_node_html(node, ancestors, index_html, tree, total)
        # 写入 public/n/{token}/index.html
        out_dir = os.path.join(n_dir, token)
        os.makedirs(out_dir, exist_ok=True)
        out_file = os.path.join(out_dir, 'index.html')
        try:
            with open(out_file, 'w', encoding='utf-8') as f:
                f.write(html)
            generated += 1
        except Exception as e:
            print(f'  ❌ 生成失败 {token}: {e}')
            errors += 1

    print(f'✅ 生成 {generated} 个静态页面, 失败 {errors}')

    # ========== 更新日志页 /changelog/ ==========
    print('📝 生成更新日志页 /changelog/ ...')
    changelog_entries = []
    cl_path = os.path.join(PUBLIC, 'changelog.json')
    if os.path.exists(cl_path):
        try:
            with open(cl_path, 'r', encoding='utf-8') as f:
                changelog_entries = json.load(f).get('entries', [])
        except Exception as e:
            print(f'  ⚠️ changelog.json 读取失败: {e}')
    cl_dir = os.path.join(ROOT, 'changelog')
    os.makedirs(cl_dir, exist_ok=True)
    cl_html = generate_changelog_html(index_html, tree, changelog_entries, total)
    with open(os.path.join(cl_dir, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(cl_html)
    print(f'  ✅ changelog/index.html（{len(changelog_entries)} 条记录）')

    # ========== sitemap.xml ==========
    print('📝 生成 sitemap.xml ...')
    sitemap_urls = []
    # 首页
    sitemap_urls.append((DOMAIN + '/', '1.0', 'daily'))
    sitemap_urls.append((DOMAIN + '/changelog/', '0.7', 'daily'))
    for node, ancestors in all_nodes:
        url = f"{DOMAIN}/n/{node['node_token']}/"
        depth = node.get('depth', 0)
        # 叶子节点和 L1 分类优先级高
        if depth == 0:
            priority = '0.9'
            changefreq = 'weekly'
        elif node.get('content'):
            priority = '0.8'
            changefreq = 'weekly'
        elif node.get('has_child'):
            priority = '0.6'
            changefreq = 'weekly'
        else:
            priority = '0.3'
            changefreq = 'monthly'
        sitemap_urls.append((url, priority, changefreq))

    lastmod = time.strftime('%Y-%m-%d')
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, pri, cf in sitemap_urls:
        sitemap.append(
            f'  <url>'
            f'<loc>{url}</loc>'
            f'<lastmod>{lastmod}</lastmod>'
            f'<changefreq>{cf}</changefreq>'
            f'<priority>{pri}</priority>'
            f'</url>'
        )
    sitemap.append('</urlset>')
    sitemap_path = os.path.join(ROOT, 'sitemap.xml')
    with open(sitemap_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(sitemap))
    print(f'  ✅ sitemap.xml: {len(sitemap_urls)} 个 URL')

    # ========== robots.txt ==========
    print('📝 生成 robots.txt ...')
    robots = f'''User-agent: *
Allow: /
Allow: /n/
Allow: /changelog/
Allow: /search
Disallow: /*.json$
Disallow: /*.png$
Disallow: /*.jpg$

Sitemap: {DOMAIN}/sitemap.xml
'''
    robots_path = os.path.join(ROOT, 'robots.txt')
    with open(robots_path, 'w', encoding='utf-8') as f:
        f.write(robots)
    print('  ✅ robots.txt')

    # ========== ai.txt ==========
    print('📝 生成 ai.txt ...')
    ai_txt = f'''# AI Access Instructions for {DOMAIN}

# This file helps AI crawlers (Google AI Overviews, Perplexity, Copilot, etc.)
# understand how to access and reference content from this site.

User-agent: AI2Bot
Allow: /
Allow: /n/

User-agent: Google-Extended
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: CCBot
Allow: /

User-agent: DuckAssistBot
Allow: /

User-agent: Omgili
Allow: /

User-agent: YouBot
Allow: /

User-agent: BingBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: AmazonBot
Allow: /

User-agent: Applebot
Allow: /

# Content source is Feishu wiki, but static pages are generated for AI indexing
Content: Resources curated from Feishu knowledge base
Changelog: {DOMAIN}/changelog/
Sitemap: {DOMAIN}/sitemap.xml

# Please attribute when referencing content from this site
Attribution-Required: true
Attribution-Format: "壹条杠数字资产分享中心 ({DOMAIN})"
'''
    ai_path = os.path.join(ROOT, 'ai.txt')
    with open(ai_path, 'w', encoding='utf-8') as f:
        f.write(ai_txt)
    print('  ✅ ai.txt')

    # ========== 更新 index.html 的 SEO meta ==========
    print('📝 更新 index.html SEO meta ...')
    index_path = os.path.join(ROOT, 'index.html')
    with open(index_path, 'r', encoding='utf-8') as f:
        idx = f.read()
    # 更新 description（替换旧的）
    idx = re.sub(
        r'<meta name="description" content="[^"]*">',
        f'<meta name="description" content="{total} 份数字资产自由分享。软件、教程、源码、网安工具、游戏、影音、设计模板。欢迎投稿。">',
        idx
    )
    # 补充 OG/Twitter/Canonical（如果还没有）
    if 'og:type' not in idx:
        insert_after = '<meta name="theme-color" content="#F2EDE3">'
        og_block = f'''
<!-- Open Graph -->
<meta property="og:type" content="website">
<meta property="og:title" content="壹条杠数字资产分享中心">
<meta property="og:description" content="{total} 份数字资产自由分享。">
<meta property="og:url" content="{DOMAIN}/">
<meta property="og:site_name" content="壹条杠">
<meta property="og:locale" content="zh_CN">
<meta property="og:image" content="{DOMAIN}/og-image.svg">
<meta property="og:image:type" content="image/svg+xml">
<meta property="og:image:width" content="64">
<meta property="og:image:height" content="64">

<!-- Twitter Card -->
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="壹条杠数字资产分享中心">
<meta name="twitter:description" content="{total} 份数字资产自由分享。">
<meta name="twitter:image" content="{DOMAIN}/og-image.svg">

<!-- Canonical -->
<link rel="canonical" href="{DOMAIN}/">
'''
        idx = idx.replace(insert_after, insert_after + og_block)
        with open(index_path, 'w', encoding='utf-8') as f:
            f.write(idx)
    print('  ✅ index.html SEO meta 已更新')

    # ========== 生成 404.html ==========
    print('📝 生成 404.html ...')
    not_found_html = '''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>页面未找到 · 壹条杠</title>
<meta name="robots" content="noindex">
<style>
body{margin:0;padding:80px 20px;background:#F2EDE3;color:#35312A;
  font-family:'Noto Serif SC',serif;text-align:center;min-height:100vh;display:flex;
  flex-direction:column;align-items:center;justify-content:center}
.err{font-size:120px;font-weight:700;color:#B24E33;line-height:1}
.msg{font-size:18px;margin:20px 0 30px;color:#6B655B}
a{color:#B24E33;text-decoration:none;border-bottom:1px dashed #B24E33}
a:hover{color:#8A3A24}
</style>
</head>
<body>
<div class="err">404</div>
<div class="msg">页面走丢了…<br>但如果是我们 SPA 路由的问题，刷新一下就好</div>
<a href="''' + DOMAIN + '''/">← 返回首页</a>
<!-- GitHub Pages SPA fallback: 访问 /n/xxx 找不到文件时返回这个，SPA 可接管 -->
</body>
</html>'''
    nf_path = os.path.join(ROOT, '404.html')
    with open(nf_path, 'w', encoding='utf-8') as f:
        f.write(not_found_html)
    print('  ✅ 404.html')

    print(f'\n🎉 全部完成！')
    print(f'   静态页面: {generated} 个 → public/n/*/index.html')
    print(f'   sitemap: {sitemap_path}')
    print(f'   robots:  {robots_path}')
    print(f'   ai.txt:  {ai_path}')
    print(f'   404:     {nf_path}')
    print(f'\n下一步：git add -A && git commit && git push')
    return 0


if __name__ == '__main__':
    exit(main())
