#!/usr/bin/env python3
"""Compile a Psibase checkout and semantic model into an offline explorer."""
import argparse, json, subprocess, base64, io, zipfile
from pathlib import Path
from collections import defaultdict
from functools import cache
import jsonschema, re
from tree_sitter import Language, Parser
import tree_sitter_rust, tree_sitter_typescript, tree_sitter_cpp

# Scope an evidence line to its enclosing named declaration.
@cache
def ranges(blob,ext):
    language={'.rs':tree_sitter_rust.language, '.cpp':tree_sitter_cpp.language,
              '.ts':tree_sitter_typescript.language_typescript,
              '.tsx':tree_sitter_typescript.language_tsx}.get(ext)
    if not language: return []
    tree=Parser(Language(language())).parse(git('cat-file','blob',blob).encode())
    todo=[tree.root_node]
    result=[]
    while todo:
        n=todo.pop()
        if n.type in ('function_item','function_definition','method_definition','function_declaration','variable_declarator'):
            ident=n.child_by_field_name('name')
            if n.type=='variable_declarator' and n.parent.parent.type!='export_statement': continue
            if n.type=='function_definition':
                ident=n.child_by_field_name('declarator')
                if ident: ident=ident.child_by_field_name('declarator')
            if ident:
                result.append((n.start_point.row+1,n.end_point.row+1,ident.text.decode()))
        todo.extend(n.named_children)
    return result

def declaration(blob,path,line):
    found=[(a,b,k) for a,b,k in ranges(blob,Path(path).suffix) if a<=line<=b]
    a,b,k=min(found,key=lambda x:x[1]-x[0],default=(line,line,None))
    return dict(symbol=k,start=a,end=b)

def evidence(path,blob,step):
    matches=[n for n,line in enumerate(lines(blob),1) if step['anchor'] in line]
    if len(matches)!=1: return None
    n=matches[0]
    return dict(line=n,code=lines(blob)[n-1].strip(),**declaration(blob,path,n))


ROOT=Path(__file__).resolve().parent
MODEL=ROOT/'model'
def read(p): return json.loads(p.read_text())
def git(*args):
    return subprocess.check_output(['git','-C',str(repo),*args]).decode().rstrip('\n')
def tree(rev):
    return {k.split('\t',1)[1]:k.split('\t',1)[0].split()[2]
            for k in git('ls-tree','-rz',rev).split('\0') if k}
@cache
def lines(sha): return git('cat-file','blob',sha).splitlines()

def walk(node):
    yield node
    for child in node['children']:
        yield from walk(child)

def scenarios(node):
    return {f for n in walk(node) for f in n['scenarioIds']}

def check_layers(components,actors,layers):
    kinds=[k for row in layers for k in row['kinds']]
    if len(set(kinds))!=len(kinds):raise ValueError('duplicate layer kind')
    missing={p['kind'] for p in [*components.values(),*actors.values()]}-set(kinds)
    if missing:raise ValueError('unassigned layer kind: '+str(missing))

def check_scenario(f):
    interactions=f['interactions']
    if any(s['kind']=='handoff' for s in interactions[:-1]):
        raise ValueError('handoff must end the scenario: '+f['id'])
    if 'phases' in f:
        starts=[phase['start'] for phase in f['phases']]
        if starts!=sorted(set(starts)) or starts[0]!=1 or starts[-1]>len(interactions):
            raise ValueError('invalid phase boundaries: '+f['id'])

def source_path(step,cs):
    return step.get('sourcePath',cs[step['source']]['path'])

decisions=read(ROOT/'decisions.json')

def ownership(path):
    for rule in decisions['ownership']:
        root=rule['path']
        if path==root or (root.endswith('/') and path.startswith(root)):
            return rule

def bind_review(example):
    """Resolve local names against reviewed identities without merging distinct records."""
    check_identity(example['before']['scenarios'],example['after']['scenarios'],example.get('scenarioRenames',{}))
    aliases=decisions.get('scenarioAliases',{})
    def canonical(i):return aliases.get(i,i)
    example['primary']=canonical(example['primary'])
    if 'scenarioRenames' in example:
        example['scenarioRenames']={canonical(i):reason for i,reason in example['scenarioRenames'].items()}
    for side in ('before','after'):
        data=example[side]
        components=data['components']
        ids={}
        for key,c in components.items():
            # Helper anchors as well as primary files can identify a component.
            sources=[c['path']]+[source_path(s,components) for f in data['scenarios']
                                for s in f['interactions'] if s['source']==key]
            owners={rule['owner'] for path in sources if (rule:=ownership(path)) and key not in rule['exceptions']}
            if len(owners)>1:raise ValueError('conflicting ownership for '+key)
            ids[key]=next(iter(owners),key)
        if len(set(ids.values()))!=len(ids):raise ValueError('multiple components claim the same owner')
        data['components']={ids[i]:c for i,c in components.items()}
        for f in data['scenarios']:
            key=f['id']
            f['id']=canonical(key)
            if key in aliases:f['name']=decisions['scenarios'][f['id']]['name']
            for s in f['interactions']:
                for field in ('sender','receiver','source'):s[field]=ids.get(s[field],s[field])
        for node in walk(data['root']):node['scenarioIds']=[canonical(i) for i in node['scenarioIds']]
    return example

def check_decisions(cs,flows,historical=False):
    # These decisions live outside the candidate model, including during patch validation.
    def check_file(path,component):
        rule=ownership(path)
        if rule and component not in [rule['owner'],*rule['exceptions']]:
            raise ValueError(f"{path} belongs to {rule['owner']}, not {component}. {rule['reason']}")
    if not historical:
        for rule in decisions['ownership']:
            if rule['owner'] not in cs:raise ValueError('review missing owner in decisions.json: '+rule['owner'])
    for key,component in cs.items():check_file(component['path'],key)
    seen=set()
    for f in flows:
        key=f['id']
        if key in seen:raise ValueError('duplicate scenario '+key)
        seen.add(key)
        decision=decisions['scenarios'].get(key)
        if decision and decision['name']!=f['name']:
            raise ValueError(f"{key}: preserve {decision['name']!r}. {decision['reason']}")
        persona=decisions['accessReview'].get(key)
        if persona and f['entry']['access'].get(persona)!='notFound':
            raise ValueError(f"{key}: review the new entry point and update decisions.json with its evidence")
        for s in f['interactions']:
            if s['source'] not in cs:raise ValueError('unknown source '+s['source'])
            check_file(source_path(s,cs),s['source'])
    if not historical:
        missing=(set(decisions['scenarios'])|set(decisions['accessReview']))-seen
        if missing:raise ValueError('review missing scenario IDs in decisions.json: '+str(sorted(missing)))

def check_entry(f,actors,components,roles):
    step=f['interactions'][0]
    entry=f['entry']
    kind=entry['kind']
    a,b=step['sender'],step['receiver']
    def participant(i):return (actors.get(i) or components.get(i) or {}).get('kind')
    if set(entry['access'])!=set(roles):
        raise ValueError('entry must cover the personas in scope: '+f['id'])
    verified='verified' in entry['access'].values()
    if kind=='interface':
        valid=(step['kind']=='interaction' and participant(a)=='Actor' and b in components
               and participant(b) in ('UI','CLI') and step['source']==b
               and source_path(step,components)==components[b]['path'])
    elif kind=='test':
        valid=participant(a)=='Test' and step['source']==a and not verified
    else:
        valid=(a in components and participant(a) not in ('UI','CLI','Test')
               and participant(b) in ('Plugin','Service','Gateway') and step['source']==b and not verified)
    if not valid or ('notFound' in entry['access'].values() and not entry.get('note')):
        raise ValueError(f"{f['id']}: unsupported {kind} entry or persona access claim")

def check_identity(old,new,renames):
    before={f['id']:f['name'] for f in old}
    after={f['id']:f['name'] for f in new}
    changes={i for i in before.keys() & after.keys() if before[i]!=after[i]}
    if changes!=set(renames) or not all(isinstance(v,str) and v.strip() for v in renames.values()):
        raise ValueError('use stable scenario names or document intentional renames in scenarioRenames: '+str(changes))


def index(scoped=False):
    components=read(MODEL/'components.json')
    actors=read(MODEL/'actors.json')
    paths=[p for p in sorted(MODEL.glob('*.json')) if p.stem not in ('components','actors','personas','architecture','layers')]
    docs=[read(p) for p in paths]
    personas=read(MODEL/'personas.json')
    groups=read(MODEL/'architecture.json')
    layers=read(MODEL/'layers.json')
    jsonschema.validate(dict(layers=layers,architecture=groups,personas=personas,components=components,actors=actors,domains=docs),read(ROOT/'schema.json'))
    check_layers(components,actors,layers)
    check_decisions(components,[f for d in docs for f in d["scenarios"]],historical=scoped)
    # Each endpoint has one stable spatial location, even across scenarios.
    leaves=set(components)|set(actors)
    if leaves.intersection(groups):raise ValueError('architecture ID collision')
    placed=set()
    def place(i):
        if i in placed:raise ValueError('duplicate or cyclic architecture member: '+i)
        placed.add(i)
        if i in groups:
            for child in groups[i]['children']:place(child)
        elif i not in leaves:raise ValueError('unknown architecture member: '+i)
    place('system')
    missing=(leaves|set(groups))-placed
    if missing:raise ValueError('unplaced architecture members: '+str(sorted(missing)))
    caps=[]
    for path,doc in zip(paths,docs):
        if doc['root']['id']!=path.stem: raise ValueError('capability file must use its ID as filename')
        caps.append(dict(doc['root'],scenarios=doc['scenarios']))
    refs=defaultdict(set)
    links=defaultdict(set)
    seen=set(components)|{'all'}
    def bind(id):
        if id in seen: raise ValueError('duplicate id '+id)
        seen.add(id)
    for key,c in components.items():
        refs[c['path']].add(key)
    for cap in caps:

        available={f['id'] for f in cap['scenarios']}
        assigned=set()
        for child in walk(cap):
            bind(child['id'])
            assigned.update(child['scenarioIds'])
        if assigned!=available: raise ValueError('unmapped or unknown scenario in '+cap['id'])
        for f in cap['scenarios']:
            bind(f['id'])
            # Replay can only resume in the current call stack. Explicit returns
            # stay in the sequence, while skipped returns are inferred for playback.
            check_scenario(f)
            entry=f['interactions'][0]
            check_entry(f,actors,components,[p['id'] for p in personas if cap['id'] in p['roots']])
            stack=[entry['sender']]
            for n,s in enumerate(f['interactions']):
                a,b=s['sender'],s['receiver']
                if a not in stack:raise ValueError(f"{f['id']} step {n+1}: disconnected sender {a}")
                while stack[-1]!=a:stack.pop()
                if s['kind']=='return':
                    if len(stack)<2 or stack[-2]!=b:
                        raise ValueError(f"{f['id']} step {n+1}: unexpected return to {b}")
                    stack.pop()
                elif a!=b:stack.append(b)
                refs[source_path(s,components)].add(s["source"])
                for k in ('sender','receiver','source'):
                    i=s[k]
                    if k!='source' and i in actors: continue
                    if i not in components: raise ValueError('unknown component '+i)
                    links[i].add((cap['id'],f['id']))
    roots={c['id'] for c in caps}
    if len({r['id'] for r in personas})!=len(personas): raise ValueError('duplicate persona')
    if {i for r in personas for i in r['roots']}!=roots: raise ValueError('unknown or unreachable persona root')
    for role in personas:
        reachable={k['id']:k for c in caps if c['id'] in role['roots'] for k in walk(c)}
        visited=set()
        def check(i,ancestors):
            if i in ancestors: raise ValueError('cyclic capability reference: '+i)
            if i not in reachable: raise ValueError('unreachable capability: '+i)
            if i in visited:return
            k=reachable[i]
            for dest in [n['id'] for n in k['children']]+k.get('uses',[]):
                check(dest,ancestors|{i})
            visited.add(i)
        for i in role['roots']:check(i,set())
    return components,caps,{p:sorted(v) for p,v in refs.items()},links

def report(paths):
    hits=[]
    for p in sorted(set(paths)):
        rule=ownership(p)
        direct=sorted(set(refs.get(p,[]))|({rule['owner']} if rule else set()))
        candidates=sorted(set(pair for i in direct for pair in links[i]))
        subs=sorted({k['id'] for c in caps for k in walk(c) if k is not c and any((c['id'],f) in candidates for f in scenarios(k))})
        sourceMatches=[(c['id'],n['id']) for c in caps for n in walk(c) if p in n.get('sources',[])]
        roots={c for c,f in candidates}|{c for c,n in sourceMatches}
        hit_ids={n for c,n in sourceMatches}|set(subs)|roots
        via=set()
        def related(node):
            if node['id'] in hit_ids:return True
            if any([related(k) for k in node['children']]+[related(lookup[i]) for i in node.get('uses',[])]):
                via.add(node['id'])
                return True
            return False
        lookup={n['id']:n for c in caps for n in walk(c)}
        roots.update(c['id'] for c in caps if related(c))
        roles=[r['id'] for r in read(MODEL/'personas.json') if roots.intersection(r['roots'])]
        hits.append(dict(path=p,ownership=rule,viaReferences=sorted(via),personas=roles,sourceMatches=[n for c,n in sourceMatches],subcapabilities=subs,components=direct,scenarios=sorted({f for c,f in candidates}),
                         capabilities=sorted(roots)))
    return hits

def changes(base,head):
    return report(filter(None,git('diff','--no-renames','--name-only','-z',base,head,'--').split('\0')))

def rank(hits,base,head):
    # Keep the broad candidates too. A callee, macro or new declaration can affect other steps.
    before,after=tree(base),tree(head)
    for hit in hits:
        if not hit['components']: continue
        path=hit['path']
        patch=git('diff','--no-renames','--no-ext-diff','--no-textconv','-U0',base,head,'--',path)
        hunks=re.findall(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@',patch,re.M)
        matches=set()
        for files,side in [(before,0),(after,2)]:
            if path not in files: continue
            for c in caps:
                for f in c['scenarios']:
                    for step in f['interactions']:
                        if source_path(step,components)!=path: continue
                        d=evidence(path,files[path],step)
                        if not d: continue
                        for h in hunks:
                            first,count=int(h[side]),int(h[side+1] or 1)
                            if count and first<=d['end'] and first+count>d['start']:
                                matches.add((f['id'],step['action'],d['symbol'] or '(line)'))
        hit['priority']=[dict(scenario=f,step=a,declaration=k) for f,a,k in sorted(matches)]

def publish_guide(directory):
    from html import escape
    raw=(ROOT/'GROUPING.md').read_bytes()
    download=base64.b64encode(raw).decode()
    blocks=[]
    # The guide uses only headings, paragraphs, single-line list items and emphasis.
    for line in raw.decode().splitlines():
        if not line.strip():continue
        text=escape(line)
        text=re.sub(r'[*]([^*]+)[*]',r'<em>\1</em>',text)
        text=re.sub(r'(https://[^ ]+)',r'<a href="\1">Source</a>',text)
        if text.startswith('# '):blocks.append('<h1>'+text[2:]+'</h1>')
        elif text.startswith('## '):blocks.append('<h2>'+text[3:]+'</h2>')
        elif text.startswith('- '):blocks.append('<p class="item">• '+text[2:]+'</p>')
        else:blocks.append('<p>'+text+'</p>')
    page="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Grouping instructions</title>
<style>
body{font:16px/1.6 system-ui,sans-serif;color:#25324a;max-width:760px;padding:0 5%;margin:3em auto 6em}
h1,h2{line-height:1.2;letter-spacing:-.03em;color:#151f35}h2{margin-top:1.8em}
a{color:#5940ca}.item{padding-left:1em;text-indent:-.9em}
header{display:flex;align-items:center;justify-content:space-between;gap:1em;font-size:14px}
header a:last-child{padding:9px 15px;background:#5e46d1;color:white;border-radius:8px;text-decoration:none}
</style><header><a href="./">‹ Atlas</a><a download="GROUPING.md" href="data:text/markdown;base64,"""
    (directory/'grouping.html').write_text(page+download+'">Download GROUPING.md</a></header><main>'+'\n'.join(blocks)+'</main></html>')

def review_text(model):
    """A deterministic JSON projection with one semantic record per line."""
    compact=lambda obj: json.dumps(obj,ensure_ascii=False)
    rows=[dict(persona=model['persona'])]
    for node in walk(model['root']):
        rows.append(dict(capability=node['id'],**{k:v for k,v in node.items() if k not in ('children','id')},
                         children=[c['id'] for c in node['children']]))
    for group in ['actors','components']:
        for key,value in sorted(model[group].items()):
            rows.append({group[:-1]:key,**value})
    for flow in model['scenarios']:
        rows.append(dict(scenario=flow['id'],entry=flow['entry'],name=flow['name'],description=flow['description']))
        phases={p['start']:p['name'] for p in flow.get('phases',[])}
        for i,s in enumerate(flow['interactions'],1):
            if i in phases:rows.append(dict(phase=phases[i]))
            rows.append(dict(interaction=s['action'],**{k:v for k,v in s.items() if k!='action'}))
    return '[\n'+',\n'.join('  '+compact(x) for x in rows)+'\n]\n'


def historical_reviews():
    import difflib
    from collections import defaultdict
    examples=[]
    for path in sorted((ROOT/'history').glob('*.json'),reverse=True):
        example=bind_review(read(path))
        base,commit=example['base'],example['commit']
        try:
            parent=git('rev-parse','--verify','--quiet',commit+'^')
        except subprocess.CalledProcessError:
            continue
        if parent!=base:raise ValueError('unexpected first parent for '+commit)
        old,new=example['before'],example['after']
        check_identity(old['scenarios'],new['scenarios'],example.get('scenarioRenames',{}))
        texts=[review_text(model) for model in (old,new)]
        example['patch']='diff --git a/review-scope.json b/review-scope.json\n'+''.join(
            difflib.unified_diff(*(t.splitlines(True) for t in texts),'a/review-scope.json','b/review-scope.json'))
        for side,rev,plain in zip(('before','after'),(base,commit),texts):
            data=example[side]
            files=tree(rev)
            links=defaultdict(set)
            check_layers(data['components'],data['actors'],read(MODEL/'layers.json'))
            root=data['root']
            if set(scenarios(root))!={f['id'] for f in data['scenarios']}:raise ValueError('unmapped review scenario')
            schema=read(ROOT/'schema.json')
            for key in ('components','actors','personas'):
                value=[data['persona']] if key=='personas' else data[key]
                jsonschema.validate(value,dict(schema['properties'][key],**{'$defs':schema['$defs']}))
            jsonschema.validate(dict(root=root,scenarios=data['scenarios']),
                                dict(schema['properties']['domains']['items'],**{'$defs':schema['$defs']}))
            check_decisions(data['components'],data['scenarios'],historical=True)
            for f in data['scenarios']:
                check_scenario(f)
                check_entry(f,data['actors'],data['components'],[data['persona']['id']])
                stack=[f['interactions'][0]['sender']]
                for s in f['interactions']:
                    for i in (s['sender'],s['receiver'],s['source']):
                        if i in data['actors']:continue
                        if data['components'][i]['path'] not in files:raise ValueError('missing participant '+i)
                        links[i].add((root['id'],f['id']))
                    while stack and stack[-1]!=s['sender']:stack.pop()
                    if not stack:raise ValueError('disconnected review step '+s['action'])
                    if s['kind']=='return':
                        stack.pop()
                        if not stack or stack[-1]!=s['receiver']:raise ValueError('bad review reply')
                    elif s['receiver']!=s['sender']:stack.append(s['receiver'])
                    source=source_path(s,data['components'])
                    resolved=evidence(source,files[source],s)
                    if not resolved:raise ValueError('ambiguous review anchor '+rev+' '+source+' '+s['anchor'])
                    s.update(resolved)
            root['scenarios']=data['scenarios']
            example[side]=dict(sha=rev,caps=[root],personas=[data['persona']],components=data['components'],
                               actors=data['actors'],links={i:sorted(v) for i,v in links.items()},raw=plain)
        def unmatched(a,b):
            # Match ordered interaction content, ignoring source locations.
            key=lambda s:tuple(s[k] for k in ('sender','receiver','kind','action','data'))
            remaining=set(range(len(a)))
            for i,j,n in difflib.SequenceMatcher(None,list(map(key,a)),list(map(key,b)),autojunk=False).get_matching_blocks():
                remaining.difference_update(range(i,i+n))
            return sorted(remaining)
        for side,other in [('before','after'),('after','before')]:
            flows=example[side]['caps'][0]['scenarios']
            others={f['id']:f['interactions'] for f in example[other]['caps'][0]['scenarios']}
            example[side]['changed']={f['id']:unmatched(f['interactions'],others.get(f['id'],[])) for f in flows}
        hits=changes(base,commit)
        rank(hits,base,commit)
        example['hits']=hits
        examples.append(example)
    return examples


def build(output=None):
    scoped = output is not None
    files=tree(sha)
    sourceRefs=defaultdict(list)
    for c in caps:
        for n in walk(c):
            for path in n.get('sources',[]):sourceRefs[path].append(n['id'])
    missing=(refs.keys()|sourceRefs.keys())-files.keys()
    if missing: raise ValueError('missing paths: '+str(missing))
    baseline=read((output if scoped else ROOT)/'baseline.json')
    stale=[p for p in sorted(refs.keys()|sourceRefs.keys()) if files.get(p)!=baseline['files'].get(p)]
    for cap in caps:
        for f in cap['scenarios']:
            for s in f['interactions']:
                path=source_path(s,components)
                d=evidence(path,files[path],s)
                if not d: raise ValueError(f"{f['id']} {path}: {s['anchor']!r} missing or ambiguous")
                s.update(d)
    if args.command=='check-patch':
        if stale: print('source baseline review required:',stale)
        return
    examples=[] if scoped else historical_reviews()
    if args.command=='validate':
        print(f'{sum(1 for c in caps for k in walk(c))} capabilities, {len(components)} components, {len(files)} tracked paths.')
        if stale: raise ValueError('review changes before refreshing baseline: '+str(stale))
        return
    for cap in caps:
        for f in cap['scenarios']:
            for s in f['interactions']:del s['anchor']
    data=dict(ownership=decisions['ownership'],layers=read(MODEL/'layers.json'),architecture=read(MODEL/"architecture.json"),sourceRefs=sourceRefs,personas=read(MODEL/'personas.json'),actors=read(MODEL/"actors.json"),sha=sha,baseline=baseline['revision'],stale=stale,components=components,caps=caps,
              refs=refs,links={i:sorted(v) for i,v in links.items()},examples=examples)
    optional=[]
    if scoped:
        data['trial']=True
    if not scoped and (ROOT/'comparison.json').exists():
        from model_patch import digest,snapshot
        preview=read(ROOT/'comparison.json')
        if preview['target']==digest(snapshot(MODEL)):
            data['comparison']=preview
            optional.append(ROOT/'comparison.json')
    html=(ROOT/'template.html').read_text().replace('__MODEL__',json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c'))
    if scoped:
        compiled={p.name:p.read_bytes() for p in sorted(MODEL.glob('*.json'))}
        compiled['baseline.json']=(output/'baseline.json').read_bytes()
        compiled['schema.json']=(ROOT/'schema.json').read_bytes()
        compiled['provenance.json']=(output/'provenance.json').read_bytes()
        write_page(html,compiled,output/'index.html')
        publish_guide(output)
        return
    optional.extend(p for p in sorted((ROOT/'compiler').rglob('*')) if p.is_file()
                    and 'node_modules' not in p.parts and '__pycache__' not in p.parts
                    and p.suffix in ('.md','.py','.cjs','.json'))
    files_to_embed=optional+sorted((ROOT/'history').glob('*.json'))+sorted((ROOT/'history').glob('*.md'))+[ROOT/n for n in ['COMPILE.md','facts.py','decisions.json','test_decisions.py','model_patch.py','README.md','atlas.py','requirements.txt','review.yml','REVIEW.md','GROUPING.md','baseline.json','schema.json','template.html']]+sorted(MODEL.glob('*.json'))
    out=ROOT/'dist/index.html'
    entries={p.relative_to(ROOT).as_posix():p.read_bytes() for p in files_to_embed}
    entries['.gitignore']=b'dist/\n.openai/\n.venv/\n__pycache__/\n*.py[cod]\n*.sqlite*\n.env\n.env.*\n'
    write_page(html,entries,out)
    publish_guide(out.parent)
    print(out,'review required:',stale)

def write_page(html,entries,out):
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z:
        for path,content in entries.items():
            info=zipfile.ZipInfo('atlas/'+path)
            z.writestr(info,content,compress_type=zipfile.ZIP_DEFLATED)
    html=html.replace('__KIT__',base64.b64encode(archive.getvalue()).decode())
    out.parent.mkdir(exist_ok=True)
    out.write_text(html)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['build','validate','affected','show','baseline'])
    p.add_argument('--repo',type=Path,default=ROOT.parent)
    p.add_argument('--rev',default='HEAD')
    p.add_argument('--base')
    p.add_argument('--file',action='append')
    p.add_argument('--id')
    args=p.parse_args()
    repo=args.repo
    sha=git('rev-parse','--verify',args.rev+'^{commit}')
    components,caps,refs,links=index()
    if args.command=='affected':
        if not (args.file or args.base): p.error('supply --base or --file')
        hits=report(args.file) if args.file else changes(args.base,sha)
        if not args.file: rank(hits,args.base,sha)
        print(json.dumps(dict(base=args.base,head=sha,files=hits,
            review=[f"model/{i}.json" for i in sorted({i for h in hits for i in h['capabilities']})],
            discovery=[h['path'] for h in hits if not h['capabilities']]),indent=2))
    elif args.command=='show':
        rows=[components.get(args.id)] if args.id in components else [x for c in caps for x in [*walk(c),*c['scenarios']] if x['id']==args.id]
        if not rows: p.error('unknown id')
        print(json.dumps(dict(entity=rows[0],resolvedScenarios=sorted(scenarios(rows[0])) if 'children' in rows[0] else [],usedBy=sorted(links.get(args.id,[]))),indent=2))
    elif args.command=='baseline':
        files=tree(sha)
        (ROOT/'baseline.json').write_text(json.dumps(dict(revision=sha,files={p:files[p] for p in sorted(refs.keys()|{p for c in caps for k in walk(c) for p in k.get('sources',[])})}),indent=2)+'\n')
    else: build()
