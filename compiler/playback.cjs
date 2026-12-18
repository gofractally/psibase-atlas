const assert = require('node:assert/strict');
const fs=require('node:fs');
const html=fs.readFileSync(process.argv[2],'utf8');
const script=html.split('<script>')[1].split('</script>')[0];
const src=script.slice(0,script.indexOf('    window.onhashchange'));
eval(src+`
let n=0,m=0,h=0,legs=0;
for(const role of D.personas){
 persona=role;
 for(const id of role.roots){
  const c=byid(id);
  if(!c.scenarios.length)continue;
  steps=c.scenarios.flatMap(f=>f.interactions);
  for(const f of c.scenarios){
   const timeline=replay(f);
   const ps=phasesOf(f);
   assert.deepEqual(ps.flatMap(p=>p.parts),f.interactions);
   assert.deepEqual(ps.flatMap((p,i)=>timelineFor(f,i)),timeline);
   for(const [i,p] of ps.entries()){
    const beats=timelineFor(f,i);
    assert.deepEqual(beats.flatMap(b=>b.parts).filter(s=>!s.inferred),p.parts);
    assert.ok(beats.length>0);
    for(const b of beats){
     assert.ok(b.parts.length<=2);
     assert.ok(b.parts.filter(s=>s.kind==='return').length<=1);
     if(b.parts.length===2){
      assert.equal(b.parts[0].sender,b.parts[1].receiver);
      assert.equal(b.parts[0].receiver,b.parts[1].sender);
     }
     const svg=diagram([f],b,i);
    if(f.entry.kind!=='interface')assert.ok(!/Recovery UI|Inferred web interface|data-unit="@User"/.test(svg));
    for(const s of b.parts){
      const seq=sequenceBody(f);
      for(const word of arrowLabel(s))assert.ok(seq.includes('>'+esc(word)+'</text>'));
    }
     assert.ok(svg.includes('class="payload"'));
     assert.ok(!/undefined|NaN/.test(svg));
    }
    const staticSvg=diagram([f],null,i);
    assert.ok(staticSvg.includes('class="wire"'),f.id);
   }
   const all=timeline.flatMap(b=>b.parts);
   for(const [i,s] of all.entries()){
    if(i)assert.equal(s.sender,all[i-1].receiver,f.id+' '+i);
   }
   assert.deepEqual(all.filter(s=>!s.inferred),f.interactions);
   if(f.interactions.at(-1).kind!=='handoff')assert.equal(all.at(-1).receiver,(f.entry.kind==='interface'?f.interactions[0].receiver:f.interactions[0].sender));else assert.equal(all.at(-1),f.interactions.at(-1));
   if(f.entry.kind==='interface')assert.equal(kind(f.interactions[0].sender),'Actor');
   if(f.entry.kind==='interface')assert.ok(['UI','CLI'].includes(kind(f.interactions[0].receiver)));
   for (const beat of timeline) {
    for(const shown of [c.scenarios,[f]]) {
     const svg=diagram(shown,beat);
     assert.ok(!/undefined|NaN/.test(svg),f.id);
     assert.equal((svg.split('class="motion"')[1].match(/<path /g)||[]).length,beat.parts.length);
     assert.ok(svg.includes('data-unit="'+f.interactions[0].sender+'"'));
    }
   }
   n++;m+=timeline.length;h+=f.interactions.length;legs+=all.length;
  }
 }
}
console.log({scenarios:n,frames:m,steps:h,legs});
`);
