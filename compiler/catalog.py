"""Psibase-specific manifest facts. Keep separately from the generic semantic IR."""
import posixpath
from inventory import Path, contents, tomllib, re, write, defaultdict

def catalog(repo,inv,out):
    files=inv['files']
    packages=[]; interfaces=[]; plugins=[]; targets=[]; services=[]; apps=[]; aliases=[]
    contracts=defaultdict(list)
    for path,r in files.items():
        if r.get('component'):contracts[r['component']].append(path)
    for path,r in files.items():
        if r.get('component'):
            plugins.append(dict(name=r['component'],path=path,crate=r['name'],
               kind='plugin' if '/plugin/' in path else 'component',
               dependencies=[dict(name=k,manifests=contracts.get(k,[])) for k in r['bindings']]))
        if r.get('status')=='wit':
            interfaces.append(dict(path=path,definitions=r['wit']))
        if path.startswith('packages/') and path.endswith('/ui/package.json'):
            apps.append(dict(path=path,name=r.get('name'),html=path.removesuffix('package.json')+'index.html' in files))
        if r.get('psibase'):
            meta=r['psibase']
            if 'plugins' in meta or 'server' in meta:
                services.append(dict(path=path,name=r['name'],**meta))
    paths=((p,r) for p,r in files.items() if r.get('manifest') in ('cmake','cargo') or r['status']=='symlink')
    for path,raw in contents(repo,paths):
        text=raw.decode(errors='replace')
        if files[path]['status']=='symlink':
            dest=posixpath.normpath(posixpath.join(posixpath.dirname(path),text))
            aliases.append(dict(path=path,target=dest,tracked=dest in files))
        elif path.endswith('Cargo.toml'):
            if files[path].get('error'):continue
            metadata=tomllib.loads(text).get('package',{}).get('metadata',{})
            meta=metadata.get('psibase',{})
            bindings=metadata.get('component',{}).get('target',{}).get('dependencies',{})
            for plugin in plugins:
                if plugin['path']!=path:continue
                for edge in plugin['dependencies']:
                    spec=bindings[edge['name']]
                    if isinstance(spec,dict) and 'path' in spec:
                        dest=posixpath.normpath(posixpath.join(posixpath.dirname(path),spec['path']))
                        edge['declaredPath']=dest
                        edge['contractVerified']=any(row[1]=='package' and row[2]==edge['name']
                                                      for row in files.get(dest,{}).get('wit',[]))
            if 'package-name' in meta:
                packages.append(dict(name=meta['package-name'],path=path,services=meta.get('services',[]),
                                     dependencies=sorted(meta.get('dependencies',{}))))
        else:
            for match in re.finditer(r'(?ms)^[ \t]*psibase_package\(\s*(.*?)^\s*\)',text):
                body=match[1]
                name=re.search(r'(?m)^\s*NAME\s+([\w+-]+)',body)
                if name:
                    packages.append(dict(name=name[1],path=path,line=text.count('\n',0,match.start())+1,
                        services=re.findall(r'(?m)^\s*SERVICE\s+([\w+-]+)',body),
                        dependencies=sorted(set(re.findall(r'"([\w+-]+)\(\^',body)))))
            for match in re.finditer(r'(?m)^[ \t]*(add_(?:\w+_)?service)\(\s*"\$\{suffix\}"\s+(\S+)\s+([^\s)]+)',text):
                targets.append(dict(path=path,line=text.count('\n',0,match.start())+1,macro=match[1],
                                    name=match[2],source=match[3]))
    data=dict(packages=packages,componentManifests=plugins,uiManifests=apps,serviceMetadata=services,
              serviceTargets=targets,witFiles=interfaces,symlinks=aliases)
    counts={k:len(v) for k,v in data.items()}
    counts['bindingNamesWithSingleTarget']=sum(len(edge['manifests'])==1 for p in plugins for edge in p['dependencies'])
    counts['bindingsWithWitPackage']=sum(bool(edge.get('contractVerified')) for p in plugins for edge in p['dependencies'])
    print(counts)
    write(out/'catalog.json',dict(revision=inv['revision'],counts=counts,**data))
