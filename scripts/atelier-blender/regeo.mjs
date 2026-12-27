// 庭（Yard）以外の形を、焼いたときの書き出し（old）のものに戻す。node regeo.mjs old.glb new.glb out.glb
import {NodeIO} from '@gltf-transform/core'; import {ALL_EXTENSIONS} from '@gltf-transform/extensions'; import {prune} from '@gltf-transform/functions';
const io=new NodeIO().registerExtensions(ALL_EXTENSIONS); const [o,n,out]=process.argv.slice(2);
const A=await io.read(o),B=await io.read(n); const old=Object.fromEntries(A.getRoot().listNodes().map(x=>[x.getName(),x])); const buf=B.getRoot().listBuffers()[0];
for(const x of B.getRoot().listNodes()){ const m=x.getMesh(); if(!m) continue; const nm=x.getName(); const q=old[nm]; if(!q){console.log('MISSING',nm);continue}
 const P=m.listPrimitives(),Q=q.getMesh().listPrimitives(); if(P.length!==Q.length) throw nm; let diff=0;
 P.forEach((p,i)=>{ const r=Q[i]; if(p.getMaterial()?.getName()!==r.getMaterial()?.getName()) throw 'mat '+nm;
  const same=(a,b)=>a&&b&&a.getCount()===b.getCount()&&a.getArray().every((v,k)=>Math.abs(v-b.getArray()[k])<1e-6);
  if(!same(p.getIndices(),r.getIndices())||p.listSemantics().some(s=>!same(p.getAttribute(s),r.getAttribute(s)))) diff++;
  if(nm==='Yard') return;
  for(const s of p.listSemantics()) p.setAttribute(s,null);
  const cp=a=>B.createAccessor().setType(a.getType()).setArray(a.getArray().slice()).setNormalized(a.getNormalized()).setBuffer(buf);
  for(const s of r.listSemantics()) p.setAttribute(s,cp(r.getAttribute(s))); p.setIndices(cp(r.getIndices())); });
 const T=(k)=>JSON.stringify(k.getMatrix())===JSON.stringify(x.getMatrix()); if(diff||!T(q)) console.log('changed',nm,T(q)?'':'TRANSFORM'); }
await B.transform(prune()); await io.write(out,B);
