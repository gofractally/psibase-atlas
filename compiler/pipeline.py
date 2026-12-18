"""Compile a Git revision to an Atlas model and a self-contained visualizer."""
import argparse
import shutil
import sys
import tempfile
from types import SimpleNamespace
from jobs import HERE, ROOT, Path, prepare, read, digest, write, commit, subprocess, json, re
import inventory
from catalog import catalog
import atlas

INPUTS=('task.json','AGENT.md','read.py','GROUPING.md','schema.json')
RESERVED={'architecture','actors','components','layers','personas','all','system'}
def metrics(folder):
    log=folder/'reads.jsonl'
    rows=[json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return dict(reads=len(rows),readerBytes=sum(r['bytes'] for r in rows),
                promptBytes=sum((folder/p).stat().st_size for p in INPUTS if p!='read.py'),
                resultBytes=(folder/'result.json').stat().st_size)

def verify_job(folder,plan,spec):
    key=digest({p:(folder/p).read_text() for p in INPUTS})
    if key!=plan['inputs'][spec['id']]:raise ValueError('job input changed '+spec['id'])
    task=read(folder/'task.json')
    if any(task[k]!=v for k,v in spec.items()):raise ValueError('scope changed')
    if task['revision']!=plan['revision']:raise ValueError('stale job')
    return task

def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise ValueError('duplicate record '+k)
        result[k]=v
    return result

def merge(dst,src,shared):
    for k,v in src.items():
        if dst.get(k,v)!=v or shared.get(k,v)!=v:raise ValueError('conflicting participant '+k)
        dst[k]=v

def assemble(repo,out,only=None):
    plan=read(out/'plan.json')
    inv=read(out/'inventory.json')
    if plan['inventory']!=digest(inv) or inv['revision']!=plan['revision']:raise ValueError('stale inventory')
    sha=commit(repo,plan['revision'])
    specs=plan['scope']['jobs']
    if only:specs=[s for s in specs if s['id']==only]
    if not specs:raise ValueError('no jobs selected')
    docs={}; participants={}; actors={}; roles={}; reports={}
    for spec in specs:
        name=spec['id']
        if name in RESERVED or not re.fullmatch('[a-z][a-z0-9-]*',name):raise ValueError(name)
        folder=out/'jobs'/name
        task=verify_job(folder,plan,spec)
        result=json.loads((folder/'result.json').read_bytes(),object_pairs_hook=unique)
        if set(result)!={'revision','components','actors','root','scenarios'}:raise ValueError('unexpected worker output')
        if result['revision']!=sha or result['root']['id']!=name or result['root'].get('icon')!=spec['icon']:
            raise ValueError('stale or misrouted result '+name)
        if not result['scenarios']:raise ValueError('empty result '+name)
        merge(participants,result['components'],task['shared'])
        merge(actors,result['actors'],task['actor'])
        ids=[i for c in atlas.walk(result['root']) for i in c['scenarioIds']]
        if len(ids)!=len(set(ids)):raise ValueError('scenario has multiple homes')
        docs[name]={k:result[k] for k in ('root','scenarios')}
        pers=spec['persona']
        role=roles.setdefault(pers['id'],dict(**pers,roots=[]))
        if role['name']!=pers['name']:raise ValueError('persona name conflict')
        role['roots'].append(name)
        reports[name]=dict(input=plan['inputs'][name],result=digest(result),scenarios=len(ids),
                           interactions=sum(len(f['interactions']) for f in result['scenarios']))
    layers=read(ROOT/'model/layers.json')
    architecture={'system':dict(name=plan['scope']['name'],children=[],open=True)}
    for j,layer in enumerate(layers):
        ids=sorted(k for k,v in {**actors,**participants}.items() if v['kind'] in layer['kinds'])
        if ids:
            group='layer-'+str(j)
            architecture['system']['children'].append(group)
            architecture[group]=dict(name=layer['name'],children=ids)
    with tempfile.TemporaryDirectory(dir=out) as temp:
        stage=Path(temp)
        atlas.MODEL=stage/'model'
        for k,v in dict(**docs,layers=layers,architecture=architecture,components=participants,
                       actors=actors,personas=list(roles.values())).items():
            write(atlas.MODEL/(k+'.json'),v)
        atlas.sha=sha
        atlas.repo=repo
        atlas.args=SimpleNamespace(command='build')
        atlas.components,atlas.caps,atlas.refs,atlas.links=atlas.index(scoped=True)
        files=atlas.tree(sha)
        paths=set(atlas.refs)|{p for c in atlas.caps for node in atlas.walk(c) for p in node.get('sources',[])}
        for path in paths:
            if inv['files'][path]['mode'] not in ('100644','100755') or files[path]!=inv['files'][path]['blob']:
                raise ValueError('unsupported or stale evidence '+path)
        write(stage/'baseline.json',dict(revision=sha,files={p:files[p] for p in paths}))
        manifest=dict(revision=sha,jobs=reports,inventory=plan['inventory'],schema=digest(read(ROOT/'schema.json')),
                      decisions=digest(atlas.decisions),model=digest({p.stem:read(p) for p in atlas.MODEL.glob('*.json')}),
                      evidenceFiles=len(paths))
        write(stage/'provenance.json',manifest)
        atlas.build(output=stage)
        if not only:
            write(out/'metrics.json',{s['id']:metrics(out/'jobs'/s['id']) for s in specs})
            target=out/'compiled'
            if target.exists():
                if not (target/'provenance.json').exists():raise ValueError('unmanaged output')
                target.rename(stage/'previous')
            try:
                stage.rename(target)
            except Exception:
                if (stage/'previous').exists():(stage/'previous').rename(target)
                raise
            if (target/'previous').exists():shutil.rmtree(target/'previous')
    print(json.dumps(manifest,indent=2))
    return manifest

def compile_jobs(repo,out,worker):
    plan=read(out/'plan.json')
    for spec in plan['scope']['jobs']:
        folder=out/'jobs'/spec['id']
        verify_job(folder,plan,spec)
        if not (folder/'result.json').exists():
            if not worker:raise ValueError('worker output missing in '+str(folder))
            subprocess.run(worker,cwd=folder,input='Read AGENT.md and task.json. Complete this job and write result.json.\n',
                           text=True,check=True)
        assemble(repo,out,spec['id'])
    return assemble(repo,out)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('stage',choices=['inventory','prepare','check','assemble','compile','replay'])
    cli.add_argument('--repo',type=Path,required=True)
    cli.add_argument('--out',type=Path,required=True)
    cli.add_argument('--rev',default='HEAD')
    cli.add_argument('--scope',type=Path,default=HERE/'scope.json')
    cli.add_argument('--cache',default=':memory:')
    cli.add_argument('--job')
    cli.add_argument('--worker',nargs=argparse.REMAINDER,help='executable with arguments, must be last')
    args=cli.parse_args()
    repo=args.repo.resolve()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    stage=args.stage
    if stage in ('inventory','compile','replay'):
        rev=args.rev
        if stage=='replay':rev=read(HERE/'trial/manifest.json')['revision']
        if (out/'plan.json').exists() and read(out/'plan.json')['revision']!=commit(repo,rev):
            cli.error('Use a separate output directory for each revision')
        inv=inventory.run(repo,rev,out,args.cache)
        catalog(repo,inv,out)
    if stage=='replay':
        if (out/'jobs').exists():cli.error('Replay needs a new directory')
        prepare(repo,out,HERE/'scope.json')
        plan=read(out/'plan.json')
        if plan!=read(HERE/'trial/plan.json'):raise ValueError('pinned job inputs drifted')
        for job in plan['scope']['jobs']:
            folder=out/'jobs'/job['id']
            trial=HERE/'trial/jobs'/job['id']
            if read(folder/'task.json')!=read(trial/'task.json'):raise ValueError('task drift')
            shutil.copyfile(trial/'result.json',folder/'result.json')
            rows=read(trial/'reads.json')
            (folder/'reads.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in rows))
        expected=read(HERE/'trial/manifest.json')
        if assemble(repo,out)!=expected:raise ValueError('replay drift')
        print('Pinned compilation reproduced')
    if stage in ('prepare','compile'):prepare(repo,out,args.scope)
    if stage=='compile':compile_jobs(repo,out,args.worker)
    if stage=='check':
        if not args.job:cli.error('--job required')
        assemble(repo,out,args.job)
    if stage=='assemble':assemble(repo,out)

if __name__=='__main__':main()
