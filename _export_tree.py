"""最终正确 v3：doc_count 先算自己再递归"""
import subprocess, json, time

SPACE_ID = '7716500547204828356'
ROOT = 'S1nawtO4OiWMTCk20eHcBFDQnqh'

def lc(token):
    """列出节点，自动翻页（AI_Skills 已经有 50+ 条了）"""
    r = subprocess.run(
        ['lark-cli', 'wiki', '+node-list', '--space-id', SPACE_ID,
         '--parent-node-token', token, '--as', 'user', '--format', 'json',
         '--page-all', '--page-limit', '0'],  # 翻完所有页，不限
        capture_output=True, text=True, encoding='utf-8', timeout=60
    )
    if r.returncode != 0: return []
    return json.loads(r.stdout).get('data', {}).get('nodes', [])

def walk(token, depth=0):
    children = lc(token)
    doc_count = 0
    entries = []
    for c in children:
        ntype = c.get('node_type', '')
        obj = c.get('obj_type', '')
        has_child = c.get('has_child', False)
        token_c = c.get('node_token', '')
        title = c.get('title', '')
        is_doc = (ntype == 'origin' and obj == 'docx')

        entry = {'title': title, 'node_token': token_c, 'node_type': ntype,
                 'obj_type': obj, 'depth': depth, 'has_child': has_child,
                 'children': [], 'doc_count': 0,
                 'url': f'https://z17gtemh0z6.feishu.cn/wiki/{token_c}'}

        # 关键！先算自己（如果是 docx），再加子树
        node_total = 1 if is_doc else 0

        if has_child:
            sub_count, sub_entries = walk(token_c, depth + 1)
            entry['children'] = sub_entries
            node_total += sub_count
        else:
            pass  # 叶子没有子，node_total 就是自己（已算）

        entry['doc_count'] = node_total
        doc_count += node_total
        entries.append(entry)
        time.sleep(0.06)
    return doc_count, entries

print('拉飞书...', flush=True)
total, tree = walk(ROOT)
print(f'\n✅ 总 origin+docx（不管 has_child）: {total}')
print('   预期应该是 768（之前诊断的数字）')

print('\nL1 分类：')
for n in tree:
    print(f'  {n["title"]}: {n["doc_count"]}')

out = r'g:\ce2\yitiaogeng-web\public\resources.json'
with open(out, 'w', encoding='utf-8') as f:
    json.dump({'space_id': SPACE_ID, 'generated_at': time.strftime('%Y-%m-%d %H:%M:%S'),
               'total_resources': total, 'category_tree': tree}, f, ensure_ascii=False, indent=2)
print(f'\n✅ resources.json 已更新')
