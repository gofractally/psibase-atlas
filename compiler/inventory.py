"""Deterministic Git-object inventory. Never import, build or execute target code."""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib, json, re, sqlite3, subprocess, tomllib, sys, importlib.metadata
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import facts
from tree_sitter import Language, Parser

def encode(o):
    return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def digest(o):
    return hashlib.sha256(encode(o)).hexdigest()
def write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(encode(data)+b'\n')
def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args])
def commit(repo,rev):
    return git(repo,'rev-parse','--verify','--end-of-options',rev+'^{commit}').decode().strip()
def tree(repo,rev):
    for raw in git(repo,'ls-tree','-rz',rev).split(b'\0'):
        if not raw:continue
        header,path=raw.split(b'\t',1)
        mode,typ,sha=header.decode().split()
        yield path.decode(),dict(blob=sha,mode=mode)
def contents(repo,entries):
    with subprocess.Popen(['git','-C',str(repo),'cat-file','--batch'],stdin=-1,stdout=-1) as proc:
        for path,info in entries:
            proc.stdin.write(info['blob'].encode()+b'\n')
            proc.stdin.flush()
            sha,kind,n=proc.stdout.readline().split()
            if kind!=b'blob' or sha.decode()!=info['blob']:raise ValueError(path)
            data=proc.stdout.read(int(n))
            if proc.stdout.read(1)!=b'\n':raise ValueError(path)
            yield path,data
        proc.stdin.close()

def group(path):
    p=path.split('/')
    if len(p)>3 and p[0]=='packages' and p[1] in ('system','local','user'):return '/'.join(p[:3])
    if len(p)>2 and p[0] in ('packages','libraries','rust','programs'):return '/'.join(p[:2])
    return p[0] if len(p)>1 else '.'

types={'struct_item','enum_item','type_item','class_specifier','struct_specifier','trait_item',
       'interface_declaration','class_declaration','type_alias_declaration','enum_declaration'}
parsers={ext:Parser(Language(lang())) for ext,lang in facts.languages.items()}
def syntax(src,ext):
    root=parsers[ext].parse(src).root_node
    decls=[]; imports=[]; calls=[]; dispatch=[]
    todo=[(root,None)]
    while todo:
        n,owner=todo.pop()
        line=n.start_point.row+1
        if n.type in facts.functions or n.type in types:
            name=facts.named(n)
            if name:
                if n.type in facts.functions:owner=len(decls)
                decls.append([line,n.end_point.row+1,n.type,name])
        if n.type in ('use_declaration','import_statement','preproc_include','export_statement'):
            field=n.child_by_field_name('source') or n.child_by_field_name('path')
            if field or n.type=='use_declaration':
                imports.append([line,' '.join((field or n).text.decode(errors='replace').split())[:360]])
        if n.type=='call_expression':
            target=n.child_by_field_name('function')
            if target:
                label=target.text.decode(errors='replace').strip()
                calls.append([line,owner,label[:128]])
                if label.endswith('.functionCall'):
                    args=n.child_by_field_name('arguments')
                    fields={}
                    if args and args.named_children:
                        for pair in args.named_children[0].named_children:
                            key=pair.child_by_field_name('key')
                            val=pair.child_by_field_name('value')
                            if key and val and val.type=='string':
                                fields[key.text.decode()]=val.text[1:-1].decode()
                    dispatch.append([line,fields])
        todo.extend((child,owner) for child in reversed(n.named_children))
    return dict(declarations=decls,calls=calls,imports=imports,dispatch=dispatch,parseErrors=root.has_error)

def extract(src,kind):
    if kind in parsers:return syntax(src,kind)
    text=src.decode(errors='replace')
    if kind=='.wit':
        rows=[]
        interface=None
        for num,line in enumerate(text.splitlines(),1):
            s=line.split('//')[0].strip()
            if s.startswith('}'):interface=None
            match=re.match(r'^(package|world|interface|import|export|use)\s+([^; {]+)',s)
            if match:
                what,name=match.groups()
                if what=='interface':interface=name
                rows.append([num,what,name])
            f=re.match(r'^([\w%-]+)\s*:\s*func\b',s)
            if f:rows.append([num,'function',f[1],interface])
        return dict(wit=rows)
    if kind=='Cargo.toml':
        data=tomllib.loads(text);pkg=data.get('package',{})
        meta=pkg.get('metadata',{});component=meta.get('component',{})
        psibase=meta.get('psibase',{})
        return dict(manifest='cargo',name=pkg.get('name'),dependencies=sorted(data.get('dependencies',{})),
                    component=component.get('package'),bindings=sorted(component.get('target',{}).get('dependencies',{})),
                    psibase={k:psibase[k] for k in ['plugins','server','services'] if k in psibase})
    if kind=='package.json':
        data=json.loads(text)
        return dict(manifest='npm',name=data.get('name'),dependencies=sorted(data.get('dependencies',{})))
    return dict(manifest='cmake',targets=[text[i.start():i.end()].strip()[:200] for i in
        re.finditer(r'(?im)^\s*(?:add_(?:[a-z_]*service|library|executable|plugin|web_app)|psibase_package)\s*\([^)]*\)',text)])

def run(repo,rev,out,cache):
    sha=commit(repo,rev); records=dict(tree(repo,sha))
    version=digest([hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__),ROOT/'facts.py')]+
                   [importlib.metadata.version(p) for p in ('tree-sitter','tree-sitter-cpp','tree-sitter-typescript','tree-sitter-rust')])
    db=sqlite3.connect(cache)
    db.execute('create table if not exists inventory (key text primary key, value blob)')
    misses=hits=0
    for path,info in records.items():
        info.update(group=group(path),status='submodule' if info['mode']=='160000' else 'symlink' if info['mode']=='120000' else 'listed')
    for path,src in contents(repo,((p,r) for p,r in records.items() if r['status']=='listed')):
        r=records[path]; r['bytes']=len(src)
        f=Path(path)
        kind=f.name if f.name in ('Cargo.toml','package.json','CMakeLists.txt') else f.suffix
        if kind not in parsers and kind not in ('.wit','Cargo.toml','package.json','CMakeLists.txt'):continue
        key=version+':'+kind+':'+r['blob']
        saved=db.execute('select value from inventory where key=?',(key,)).fetchone()
        if saved:
            hits+=1; fields=json.loads(saved[0])
        else:
            misses+=1
            try:fields=extract(src,kind)
            except (json.JSONDecodeError,tomllib.TOMLDecodeError) as e:fields={'error':str(e)}
            db.execute('insert into inventory values (?,?)',(key,encode(fields)))
        status=('error' if 'error' in fields else 'manifest' if 'manifest' in fields else
                'wit' if 'wit' in fields else 'partial' if fields['parseErrors'] else 'syntax')
        r.update(fields,language=kind,status=status)
    db.commit();db.close()
    groups=defaultdict(Counter);totals=Counter();contracts=defaultdict(list)
    for path,r in records.items():
        c=groups[r['group']]
        c['files']+=1;c[r['status']]+=1;c['bytes']+=r.get('bytes',0)
        for key in ('declarations','calls','imports','dispatch','targets','bindings'):c[key]+=len(r.get(key,[]))
        pkg=next((row[2] for row in r.get('wit',[]) if row[1]=='package'),None)
        if pkg:
            for row in r['wit']:
                if row[1]=='function':contracts[(pkg,row[3],row[2])].append([path,row[0]])
    for c in groups.values():totals.update(c)
    candidates=[]
    for path,r in records.items():
        for line,d in r.get('dispatch',[]):
            if all(k in d for k in ('service','plugin','intf','method')):
                method=re.sub(r'([A-Z])',r'-\1',d['method']).lower()
                matches=contracts.get((d['service']+':'+d['plugin'],d['intf'],method),[])
                if matches:candidates.append([path,line,matches])
    data=dict(format=1,revision=sha,extractor=version,totals=totals,groups=groups,files=records,witCandidates=candidates)
    write(out/'inventory.json',data)
    write(out/'coverage.json',dict(revision=sha,totals=totals,groups=groups,
            partial=[p for p,r in records.items() if r['status'] in ('error','partial','submodule')]))
    print(json.dumps(dict(totals=totals,groups=len(groups),witCandidates=len(candidates),hits=hits,misses=misses)))
    return data
