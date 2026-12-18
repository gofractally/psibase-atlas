"""Produce a change-focused evidence packet. Only read Git objects, never build the target."""
import argparse, collections, hashlib, json, re, sqlite3, subprocess
from pathlib import Path
import tree_sitter_rust as rust, tree_sitter_cpp as cpp, tree_sitter_typescript as ts
from tree_sitter import Parser, Language

languages={'.rs':rust.language,'.ts':ts.language_typescript,'.tsx':ts.language_tsx,
           '.cpp':cpp.language,'.hpp':cpp.language,'.cc':cpp.language,'.h':cpp.language}
functions={'function_item','function_definition','function_declaration','method_definition','arrow_function','function_expression'}
def named(node):
    field=node.child_by_field_name('name') or node.child_by_field_name('declarator')
    if field is None and node.type in ('arrow_function','function_expression'):
        if node.parent.type=='variable_declarator':field=node.parent.child_by_field_name('name')
        if node.parent.type=='pair':field=node.parent.child_by_field_name('key')
    if not field:return None
    return field.text.decode(errors='replace').split('(')[0].strip()[:90]

def facts(text,ext):
    if ext=='.wit':
        return [[i,i,'wit',line.strip()[:120],[]] for i,line in enumerate(text.decode(errors='replace').splitlines(),1)
                if re.match(r'^\s*(?:(?:export|import|interface|world|package)\s|[\w-]+:\s*func\b)',line)]
    if ext not in languages:return []
    root=Parser(Language(languages[ext]())).parse(text).root_node
    records=[]
    todo=[(root,None)]
    while todo:
        n,owner=todo.pop()
        if n.type in functions and (name:=named(n)):
            owner=[n.start_point.row+1,n.end_point.row+1,n.type,name,[]]
            records.append(owner)
        if n.type=='call_expression' and owner:
            target=n.child_by_field_name('function')
            if target:
                # A syntactic reference is not proof of dispatch.
                label=target.text.decode(errors='replace').splitlines()[-1].strip()[:96]
                if label and len(owner[4])<32:owner[4].append([n.start_point.row+1,label])
        todo.extend((child,owner) for child in reversed(n.named_children))
    return records

def packet(repo,base,head,cache,paths):
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args])
    def revision(expr):
        return git('rev-parse','--verify','--end-of-options',expr+'^{commit}').decode().strip()
    head=revision(head)
    base=revision(base or head+'^')
    def tree(rev):
        return {path:meta.split()[2] for raw in git('ls-tree','-rz',rev).decode().split('\0') if raw
                for meta,path in [raw.split('\t',1)] if meta.split()[1]=='blob'}
    old,new=tree(base),tree(head)
    db=sqlite3.connect(cache)
    db.execute('create table if not exists symbols (id text primary key, records text)')
    version=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    files=[]
    stats=collections.Counter()
    def records(blob,ext):
        key=version+ext+':'+blob
        row=db.execute('select records from symbols where id=?',(key,)).fetchone()
        if row:
            stats['cacheHits']+=1
            return json.loads(row[0])
        src=git('cat-file','blob',blob)
        rows=facts(src,ext)
        stats['parsedBlobs']+=1
        stats['parsedBytes']+=len(src)
        db.execute('insert or replace into symbols values (?,?)',(key,json.dumps(rows)))
        return rows
    for path in sorted(old.keys()|new.keys()):
        if old.get(path)==new.get(path) or (paths and not any(path.startswith(p) for p in paths)):continue
        ext=Path(path).suffix
        item={'file':path}
        files.append(item)
        if ext not in languages and ext!='.wit':
            item['unparsed']=True
            continue
        patch=git('--literal-pathspecs','diff','--no-ext-diff','--no-textconv','-U0',base,head,'--',path)
        hunks=re.findall(rb'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@',patch,re.M)
        for i,(side,blobs) in enumerate([('before',old),('after',new)]):
            if path not in blobs:continue
            spans=[(int(h[i*2]),int(h[i*2+1] or 1)) for h in hunks if int(h[i*2+1] or 1)]
            changed=[]
            for a,b,kind,name,calls in records(blobs[path],ext):
                overlaps=lambda lo,hi:any(lo<start+n and start<=hi for start,n in spans)
                if not overlaps(a,b):continue
                changed.append([a,b,name,[c for c in calls if overlaps(c[0],c[0])]])
            item[side]={'hunks':spans,'symbols':changed}
            stats['declarations']+=len(changed)
    db.commit()
    db.close()
    stats['changedFiles']=len(files)
    return dict(base=base,head=head,files=files),dict(stats)

if __name__=='__main__':
    import sys
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo',type=Path,default=Path.cwd())
    cli.add_argument('--rev',default='HEAD')
    cli.add_argument('--base')
    cli.add_argument('--prefix',action='append',default=[])
    cli.add_argument('--cache',default=':memory:')
    args=cli.parse_args()
    result,stats=packet(args.repo,args.base,args.rev,args.cache,args.prefix)
    print(json.dumps(result,separators=(',',':')))
    print(json.dumps(stats),file=sys.stderr)
