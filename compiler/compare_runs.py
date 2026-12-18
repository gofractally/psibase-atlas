"""Evaluate a pair of independent worker runs. Matching is a lead, never an automatic rename."""
from pathlib import Path
import json, sys
from collections import defaultdict

def collect(folder):
    data=json.loads((folder/'result.json').read_bytes())
    result=defaultdict(list)
    for f in data['scenarios']:
        steps=f['interactions']
        entry=steps[0]
        cs=data['components']
        path=entry.get('sourcePath',cs[entry['source']]['path'])
        key=(path,entry['anchor'])
        dispatch=[cs[s['receiver']]['path'] for s in steps if
                  cs.get(s['sender'],{}).get('kind')=='Runtime' and cs.get(s['receiver'],{}).get('kind')=='Plugin']
        result[key].append(dict(id=f['id'],name=f['name'],count=len(steps),entry=f['entry']['kind'],
                                dispatch=dispatch))
    return data['revision'],result

def compare(left,right):
    sha,a=collect(left)
    other,b=collect(right)
    if sha!=other:raise ValueError('compare repeated runs at the same revision')
    rows=[]
    for path,anchor in sorted(set(a)|set(b)):
        x,y=a[path,anchor],b[path,anchor]
        item=dict(path=path,anchor=anchor,left=x,right=y)
        if len(x)==len(y)==1:
            item.update(changed=[k for k in x[0] if x[0][k]!=y[0][k]])
        else:item['review']='unpaired or ambiguous'
        rows.append(item)
    return dict(revision=sha,candidates=rows)

if __name__=='__main__':
    print(json.dumps(compare(Path(sys.argv[1]),Path(sys.argv[2])),indent=2))
