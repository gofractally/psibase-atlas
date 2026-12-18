"""Diff stable model entities, then apply reviewed edits into a fresh model directory."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import tempfile

import atlas


def digest(obj):
    payload = json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(payload).hexdigest()


def snapshot(path):
    """Flatten containment into ordered ID lists. Reparenting keeps identity."""
    entities = {}
    def put(kind, key, value):
        name = kind + '/' + key
        if name in entities:
            raise ValueError('duplicate ' + name)
        entities[name] = value

    def visit(node):
        put('capability', node['id'], dict(node, children=[k['id'] for k in node['children']]))
        for child in node['children']:
            visit(child)

    for file in sorted(path.glob('*.json')):
        doc = atlas.read(file)
        if file.stem == 'layers':
            put('layout','layers',doc)
        elif file.stem == 'architecture':
            for key, value in doc.items():
                put('group', key, value)
        elif file.stem in ('components', 'actors'):
            for key, value in doc.items():
                put(file.stem[:-1], key, value)
        elif file.stem == 'personas':
            put('order', 'personas', [r['id'] for r in doc])
            for role in doc:
                put('persona', role['id'], role)
        else:
            visit(doc['root'])
            put('domain', file.stem, [f['id'] for f in doc['scenarios']])
            for flow in doc['scenarios']:
                put('scenario', flow['id'], flow)
    return entities


def diff(old, new):
    return dict(format='atlas-2', base=digest(old), target=digest(new),
                changes=[dict(key=k, before=old.get(k), after=new.get(k))
                         for k in sorted(old.keys() | new.keys()) if old.get(k) != new.get(k)])


def apply(base, patch):
    if patch['format'] != 'atlas-2' or digest(base) != patch['base']:
        raise ValueError('patch base mismatch, regenerate against the current model')
    result = dict(base)
    for op in patch['changes']:
        key = op['key']
        if result.get(key) != op['before']:
            raise ValueError('conflicting edit to ' + key)
        if op['after'] is None:
            del result[key]
        else:
            result[key] = op['after']
    if digest(result) != patch['target']:
        raise ValueError('patch target mismatch')
    return result


def preview(patch):
    """Only send the change index to the viewer. Step positions refer to the target."""
    items = []
    for edit in patch['changes']:
        kind, key = edit['key'].split('/', 1)
        if kind == 'layout':
            items.append(dict(kind=kind,id=key,change='edit' if edit['before'] else 'add'))
            continue
        if kind in ('domain', 'order'):
            continue
        a, b = edit['before'], edit['after']
        change = 'add' if a is None else 'remove' if b is None else 'edit'
        row = dict(kind=kind, id=key, change=change)
        if a is not None and (b is None or a['name'] != b['name']):
            row['oldName'] = a['name']
        if kind == 'scenario' and a and b:
            if a.get('phases') != b.get('phases'):
                row['phasesChanged'] = True
            old, new = a['interactions'], b['interactions']
            match = difflib.SequenceMatcher(None, list(map(digest, old)), list(map(digest, new)), autojunk=False)
            for tag, i, j, start, end in match.get_opcodes():
                if tag == 'equal':
                    continue
                row.setdefault('interactions', []).extend(range(start, end))
                row.setdefault('removed', []).extend(s['action'] for s in old[i:j])
        items.append(row)
    return dict(base=patch['base'], target=patch['target'], items=items)


def write_model(data, directory):
    def emit(name, value):
        if not re.fullmatch('[a-z][a-z0-9-]*', name):
            raise ValueError('invalid model file name')
        with (directory / (name + '.json')).open('x') as f:
            f.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')

    def group(kind):
        return {key.split('/', 1)[1]: v for key, v in data.items() if key.startswith(kind + '/')}

    def tree(key, parents):
        if key in parents:
            raise ValueError('cycle at ' + key)
        node = data['capability/' + key]
        return dict(node, children=[tree(i, parents | {key}) for i in node['children']])

    if 'layout/layers' in data:emit('layers',data['layout/layers'])
    emit('architecture', group('group'))
    emit('components', group('component'))
    emit('actors', group('actor'))
    emit('personas', [data['persona/' + key] for key in data['order/personas']])
    for root, scenarios in group('domain').items():
        emit(root, dict(root=tree(root, set()), scenarios=[data['scenario/' + f] for f in scenarios]))
    if snapshot(directory) != data:
        raise ValueError('unreachable or inconsistent records')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest='command', required=True)
    d = cmds.add_parser('diff')
    d.add_argument('old', type=Path)
    d.add_argument('new', type=Path)
    d.add_argument('--preview', type=Path)
    a = cmds.add_parser('apply')
    a.add_argument('old', type=Path)
    a.add_argument('patch', type=Path)
    a.add_argument('output', type=Path)
    a.add_argument('--repo', type=Path, required=True)
    a.add_argument('--rev', default='HEAD')
    args = p.parse_args()
    base = snapshot(args.old)
    if args.command == 'diff':
        patch = diff(base, snapshot(args.new))
        if args.preview:
            args.preview.write_text(json.dumps(preview(patch), indent=2) + '\n')
        print(json.dumps(patch, indent=2))
        return
    result = apply(base, atlas.read(args.patch))
    if args.output.exists():
        p.error('choose a new output directory')
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        candidate = Path(tmp) / 'model'
        candidate.mkdir()
        write_model(result, candidate)
        atlas.MODEL = candidate
        atlas.repo = args.repo
        atlas.sha = atlas.git('rev-parse', '--verify', args.rev + '^{commit}')
        atlas.components, atlas.caps, atlas.refs, atlas.links = atlas.index()
        args.command = 'check-patch'
        atlas.args = args
        atlas.build()
        candidate.rename(args.output)


if __name__ == '__main__':
    main()
