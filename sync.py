#!/usr/bin/env python3
"""飞书同步 + 更新日志 + 静态页面生成

流程：
  1. 拉取飞书知识库节点树
  2. fetch 合作中心下的文档 markdown 内容
  3. 对比上次的 resources.json，算出新增/删除的节点 → 追加到 public/changelog.json
  4. 写入 public/resources.json
  5. 调用 generate_static.py 生成 1068+ 个静态页 + /changelog/ + sitemap 等

用法：
  python3 sync.py            # 同步 + 生成静态页面
  python3 sync.py --deploy   # 同步 + 生成 + git commit + push
"""
import json
import os
import subprocess
import sys
import time

SPACE_ID = '7716500547204828356'
ROOT_TOKEN = 'S1nawtO4OiWMTCk20eHcBFDQnqh'
HERE = os.path.dirname(os.path.abspath(__file__))
RESOURCES = os.path.join(HERE, 'public', 'resources.json')
CHANGELOG = os.path.join(HERE, 'public', 'changelog.json')


def lc_list(token):
    """列出子节点（自动翻页），失败重试 3 次"""
    for _ in range(3):
        r = subprocess.run(
            ['lark-cli', 'wiki', '+node-list', '--space-id', SPACE_ID,
             '--parent-node-token', token, '--as', 'user', '--format', 'json',
             '--page-all', '--page-limit', '0'],
            capture_output=True, text=True, encoding='utf-8', timeout=120
        )
        if r.returncode == 0:
            try:
                return json.loads(r.stdout).get('data', {}).get('nodes', [])
            except Exception as e:
                print(f'   ⚠️ node-list JSON 解析失败: {e}')
        time.sleep(2)
    return []


def fetch_doc(obj_token):
    """拉取飞书 docx 的 markdown 内容"""
    r = subprocess.run(
        ['lark-cli', 'docs', '+fetch', '--doc', obj_token, '--as', 'user',
         '--doc-format', 'markdown'],
        capture_output=True, text=True, encoding='utf-8', timeout=30
    )
    if r.returncode != 0:
        return ''
    try:
        d = json.loads(r.stdout)
        if d.get('ok'):
            return d['data']['document']['content']
    except Exception:
        pass
    return ''


def walk(token, depth=0):
    """递归拉取节点树，返回 (doc_count, entries)"""
    children = lc_list(token)
    doc_count = 0
    entries = []
    for c in children:
        entry = {
            'title': c.get('title', ''),
            'node_token': c.get('node_token', ''),
            'node_type': c.get('node_type', ''),
            'obj_type': c.get('obj_type', ''),
            'obj_token': c.get('obj_token', ''),
            'depth': depth,
            'has_child': c.get('has_child', False),
            'children': [],
            'doc_count': 0,
            'url': f'https://z17gtemh0z6.feishu.cn/wiki/{c.get("node_token", "")}'
        }
        nt = 1 if (c.get('node_type') == 'origin' and c.get('obj_type') == 'docx') else 0
        if c.get('has_child'):
            sub_count, sub_entries = walk(c.get('node_token', ''), depth + 1)
            entry['children'] = sub_entries
            nt += sub_count
        entry['doc_count'] = nt
        doc_count += nt
        entries.append(entry)
        time.sleep(0.08)
    return doc_count, entries


def fetch_coop_content(nodes, in_coop=False):
    """fetch 合作中心下 3 个 docx 的 markdown 内容"""
    for n in nodes:
        if n['title'] == '合作中心':
            in_coop = True
        if in_coop and n.get('obj_type') == 'docx' and not n.get('children'):
            content = fetch_doc(n.get('obj_token', ''))
            if content:
                n['content'] = content
                print(f'   ✅ {n["title"]} ({len(content)} chars)')
        if n.get('children'):
            fetch_coop_content(n['children'], in_coop)


def flatten_tree(nodes, prefix=''):
    """树拍平 → {node_token: {title, node_token, path}}"""
    out = {}
    for n in nodes:
        path = f'{prefix} / {n["title"]}' if prefix else n['title']
        out[n['node_token']] = {
            'title': n['title'],
            'node_token': n['node_token'],
            'path': path,
        }
        if n.get('children'):
            out.update(flatten_tree(n['children'], path))
    return out


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main():
    deploy = '--deploy' in sys.argv

    # 先读旧数据（用于 diff）
    old = load_json(RESOURCES, None)
    old_flat = {}
    if old and old.get('category_tree'):
        old_flat = flatten_tree(old['category_tree'])

    print('① 拉飞书节点树...')
    total, tree = walk(ROOT_TOKEN)
    if total <= 0:
        print('❌ 拉取结果为空，中止（不覆盖现有数据）')
        return 1
    print(f'   ✅ {total} 份数字资产')

    print('② fetch 合作中心内容...')
    fetch_coop_content(tree)

    now = time.strftime('%Y-%m-%d %H:%M:%S')
    new_data = {
        'space_id': SPACE_ID,
        'generated_at': now,
        'total_resources': total,
        'category_tree': tree,
    }

    # ③ diff + 追加更新日志
    print('③ 对比新旧数据，生成更新日志...')
    added, removed = [], []
    if old_flat:
        new_flat = flatten_tree(tree)
        added = [v for t, v in new_flat.items() if t not in old_flat]
        removed = [v for t, v in old_flat.items() if t not in new_flat]
    if old_flat and (added or removed):
        cl = load_json(CHANGELOG, {'entries': []})
        entry = {
            'date': now,
            'total_before': old.get('total_resources', 0),
            'total_after': total,
            'added': added,
            'removed': removed,
        }
        cl.setdefault('entries', []).insert(0, entry)
        save_json(CHANGELOG, cl)
        print(f'   ✅ 更新日志: +{len(added)} 新增 / -{len(removed)} 删除')
    elif not old_flat:
        print('   ⚠️ 无旧数据基准，本次作为基线，不记日志')
    else:
        print('   （无增删变化，不记日志）')

    # ④ 写入 resources.json
    save_json(RESOURCES, new_data)
    print('   ✅ resources.json 已写入')

    # ⑤ 生成静态页面
    print('④ 生成静态页面...')
    r = subprocess.run([sys.executable, 'generate_static.py'], cwd=HERE,
                       capture_output=True, text=True)
    out = (r.stdout or '') + (r.stderr or '')
    for line in out.split('\n'):
        if any(k in line for k in ['✅', '📊', '🎉', '静态页面', 'sitemap', '失败', 'Error', 'Traceback']):
            print(line)
    if r.returncode != 0:
        print('❌ generate_static.py 执行失败')
        return 1

    # ⑥ 可选：提交推送
    if deploy:
        print('⑤ git commit + push...')
        msg = f'sync: {total} 份数字资产 + 静态页面'
        if added or removed:
            msg += f' (+{len(added)} / -{len(removed)})'
        subprocess.run(['git', 'add', '-A'], cwd=HERE, check=True)
        subprocess.run(['git', 'commit', '-m', msg], cwd=HERE)
        subprocess.run(['git', 'push', 'origin', 'master'], cwd=HERE)
        print('✅ 已推送')
    return 0


if __name__ == '__main__':
    sys.exit(main())
