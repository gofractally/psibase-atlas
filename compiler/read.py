"""Read Git objects through the job's pinned, metered source interface."""
import sys,json,subprocess
from pathlib import Path
here=Path(__file__).resolve().parent
def read(name):return json.loads((here/name).read_bytes())
job=read('task.json')
config=read('location.json')
inventory=json.loads(Path(config['inventory']).read_bytes())
if job['revision']!=inventory['revision']:raise ValueError('wrong input')
files=inventory['files']
def git(*argv):
    return subprocess.run(['git','-C',config['repo'],*argv],capture_output=True)
def query(op,*args):
    name=args[0]
    if op=='paths':return '\n'.join(p for p in files if name.lower() in p.lower())[:8000]
    if op=='find':
        cmd=['grep','-In','-i','-F','-e',name,job['revision'],'--']
        res=git(*cmd)
        if res.returncode>1:raise ValueError(res.stderr)
        rows=[s.split(':',1)[1][:260] for s in res.stdout.decode(errors='replace').splitlines()
              if ':' in s and (len(args)==1 or args[1].lower() in s.split(':',2)[1].lower())]
        return f'{len(rows)} hits, first 60\n'+'\n'.join(rows[:60])
    if op=='symbols':return json.dumps(files[name],separators=(',',':'))
    if op!='lines':raise ValueError(op)
    start,end=map(int,args[1:])
    raw=git('cat-file','blob',files[name]['blob'])
    raw.check_returncode()
    return '\n'.join(f'{i} {s}' for i,s in enumerate(raw.stdout.decode(errors='replace').splitlines(),1) if start<=i<=end)
output=query(*sys.argv[1:])+'\n'
with (here/'reads.jsonl').open('a') as f:
    print(json.dumps(dict(command=sys.argv[1:],bytes=len(output.encode()))),file=f)
sys.stdout.write(output)
