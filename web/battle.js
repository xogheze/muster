// Battle test: plays candidate teams with the game's own engine against real teams, and drops the worst after each round.
const BATTLE=(()=>{
const V=(document.currentScript.src.match(/\?.*/)||[''])[0],lg=p=>Math.log(p/(1-p)),sg=z=>1/(1+Math.exp(-z));
let W=[],R=null,run=0;const wait=new Map();let ids=0;
const stop=()=>{run++;W.forEach(w=>w.terminate());W=[];wait.forEach(f=>f(null));wait.clear()};
const start=()=>{if(W.length)return;const n=Math.max(1,Math.min(8,(navigator.hardwareConcurrency||4)-1));for(let i=0;i<n;i++){const w=new Worker('battle-worker.js'+V);w.onmessage=e=>{const f=wait.get(e.data.id);wait.delete(e.data.id);f?.(e.data)};w.onerror=()=>stop();W.push(w)}};
const ask=(w,m)=>new Promise(ok=>{const id=++ids;wait.set(id,ok);w.postMessage({...m,id})});
const rivals=async()=>{if(!R){const r=await fetch('rivals.json'+V);if(!r.ok)throw Error('rivals');R=await r.json()}return R};
// The browser has no copy of the battle maps, and without their obstacles brawl wins too often. The gap was measured on real battles.
const fair=(p,n,st,o)=>{const q=(p*n+1)/(n+2);return st===o?q:sg(lg(q)+(st==='c'?1:-1)*R.brawlEdge)};
const score=(t,share)=>{const c=t.c[1]?fair(t.c[0]/t.c[1],t.c[1],t.st,'c'):.5,b=t.b[1]?fair(t.b[0]/t.b[1],t.b[1],t.st,'b'):.5;return{c,b,p:share*c+(1-share)*b,n:t.c[1]+t.b[1]}};
// teams: [{st,cards,gear,keep}]. rounds: [[battles per team, teams kept after it], ...]. Every team meets the same rivals.
async function test(teams,share,rounds,tick){stop();const me=run;await rivals();start();
 let live=teams.map((t,i)=>({...t,i,c:[0,0],b:[0,0],bad:0})),k=0,done=0,lost=0;const all=live;
 let left=0;{let n=live.length;for(const [m,q] of rounds){left+=n*m;n=Math.min(n,q)}}
 for(const [m,keep] of rounds){const jobs=[];for(let j=0;j<m;j++){const s=k+j,o=(s%10)<Math.round(10*Math.min(.8,Math.max(.2,share)))?'c':'b',P=R[o],b=P[(s*7)%P.length];for(const t of live)jobs.push({t,o,b,s})}k+=m;let q=0;
  await Promise.all(W.map(async w=>{while(q<jobs.length&&run===me){const {t,o,b,s}=jobs[q++];const r=await ask(w,{a:{st:t.st,cards:t.cards,gear:t.gear,ambience:R.ambience},b:[o,...b],seed:'m'+s,flip:s%2===1});if(run!==me||!r)return;if(r.why==='load')lost++;if(lost>2){stop();return}if(r.r===null)t.bad++;else{t[o][0]+=r.r;t[o][1]++}tick?.(++done/left)}}));
  if(lost>2)throw Error('load');if(run!==me)return null;
  live=live.filter(t=>t.bad<=m/4).map(t=>({t,s:score(t,share).p})).sort((x,y)=>y.s-x.s).map(x=>x.t);const kept=live.slice(0,keep),now=live.find(t=>t.keep);if(now&&!kept.includes(now))kept.push(now);live=kept}
 W.forEach(w=>w.terminate());W=[];return live.map(t=>({i:t.i,...score(t,share)}))}
return{test,stop,rivals}})();
// Gear worth changing, and only where 11,000 simulated battles between complete real teams showed a clear gain. The rest stays as the game sets it.
const PIECE={SELF_CLEANSE:'Mercenary Hood',CASTBUBBLE:'Robe of Purity',PASSIVE_CAPE_MARTLOCK:'Martlock Cape',LIFESAVIOR:'Cleric Robe',SUMMONER_CD_REDUCTION:'Assassin Hood'};
const GEAR={c:{longbow:{head:'SELF_CLEANSE',chest:'CASTBUBBLE',cape:'PASSIVE_CAPE_MARTLOCK'}},b:{wildstaff:{chest:'LIFESAVIOR'},enigmatic:{head:'SUMMONER_CD_REDUCTION'},heavy_mace:{cape:'PASSIVE_CAPE_MARTLOCK'}}};
