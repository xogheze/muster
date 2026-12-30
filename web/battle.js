// Battle test: plays candidate teams with the game's own engine against real teams, and drops the worst after each round.
const BATTLE=(()=>{
const V=(document.currentScript.src.match(/\?.*/)||[''])[0],lg=p=>Math.log(p/(1-p)),sg=z=>1/(1+Math.exp(-z));
let W=[],R=null,run=0;const wait=new Map();let ids=0;
const stop=()=>{run++;W.forEach(w=>w.terminate());W=[];wait.forEach(f=>f(null));wait.clear()};
const start=few=>{if(W.length)return;const n=few||Math.max(1,Math.min(8,(navigator.hardwareConcurrency||4)-1));for(let i=0;i<n;i++){const w=new Worker('battle-worker.js'+V);w.onmessage=e=>{const f=wait.get(e.data.id);wait.delete(e.data.id);f?.(e.data)};w.onerror=()=>stop();W.push(w)}};
const ask=(w,m)=>new Promise(ok=>{const id=++ids;wait.set(id,ok);w.postMessage({...m,id})});
const rivals=async()=>{if(!R){const r=await fetch('rivals.json'+V);if(!r.ok)throw Error('rivals');R=await r.json()}return R};
// The browser has no copy of the battle maps, and without their obstacles brawl wins too often. The gap was measured on real battles.
const fair=(p,n,st,o)=>{const q=(p*n+1)/(n+2);return st===o?q:sg(lg(q)+(st==='c'?1:-1)*R.brawlEdge)};
// Clap callers: in 4,200 real battles of 30 December HOJ beat Golem by 17 points against clap and tied against brawl.
// The simulator agrees on who is better against clap but makes the gap half as big, and is too hard on HOJ against brawl.
const caller=(p,t,o)=>{const w=t.st==='c'&&t.cards.find(c=>c[0]==='caller')?.[1],k=o==='c'?.17:.33;return w==='hoj'?sg(lg(p)+k):w==='golem'?sg(lg(p)-k):p};
// The simulator is one opinion and the model learned from real battles is the other. While the simulator is older than the game, it counts for a third.
const blend=(p,q)=>{if(!(q>0&&q<1))return p;const k=typeof ENGINE_TODAY==='undefined'?1/3:.6;return sg(k*lg(p)+(1-k)*lg(q))};
const score=(t,share)=>{const c=blend(t.c[1]?caller(fair(t.c[0]/t.c[1],t.c[1],t.st,'c'),t,'c'):.5,t.prior?.c),b=blend(t.b[1]?caller(fair(t.b[0]/t.b[1],t.b[1],t.st,'b'),t,'b'):.5,t.prior?.b);return{c,b,p:share*c+(1-share)*b,n:t.c[1]+t.b[1]}};
// teams: [{st,cards,gear,keep}]. rounds: [[battles per team, teams kept after it], ...]. Every team meets the same rivals.
async function test(teams,share,rounds,tick,few){stop();const me=run;await rivals();start(few);
 let live=teams.map((t,i)=>({...t,i,c:[0,0],b:[0,0],bad:0})),k=0,done=0,lost=0;const all=live;
 let left=0;{let n=live.length;for(const [m,q] of rounds){left+=n*m;n=Math.min(n,q)}}
 for(const [m,keep] of rounds){const jobs=[];for(let j=0;j<m;j++){const s=k+j,o=(s%10)<Math.round(10*Math.min(.8,Math.max(.2,share)))?'c':'b',P=R[o],b=P[(s*7)%P.length];for(const t of live)jobs.push({t,o,b,s})}k+=m;let q=0;
  await Promise.all(W.map(async w=>{while(q<jobs.length&&run===me){const {t,o,b,s}=jobs[q++];const r=await ask(w,{a:{st:t.st,cards:t.cards,gear:t.gear,ambience:t.ambience},b:[o,...b],seed:'m'+s,flip:s%2===1});if(run!==me||!r)return;if(r.why==='load')lost++;if(lost>2){stop();return}if(r.r===null)t.bad++;else{t[o][0]+=r.r;t[o][1]++}tick?.(Math.min(1,++done/left))}}));
  if(lost>2)throw Error('load');if(run!==me)return null;
  live=live.filter(t=>t.bad<=m/4).map(t=>({t,s:score(t,share).p})).sort((x,y)=>y.s-x.s).map(x=>x.t);live=live.filter((t,i)=>i<keep||t.keep)}
 W.forEach(w=>w.terminate());W=[];return live.map(t=>({i:t.i,...score(t,share)}))}
return{test,stop,rivals}})();
// Gear worth changing, and only where 11,000 simulated battles between complete real teams showed a clear gain. The rest stays as the game sets it.
const PIECE={SELF_CLEANSE:'Mercenary Hood',CASTBUBBLE:'Robe of Purity',PASSIVE_CAPE_MARTLOCK:'Martlock Cape',LIFESAVIOR:'Cleric Robe',SUMMONER_CD_REDUCTION:'Assassin Hood'};
const GEAR={c:{longbow:{head:'SELF_CLEANSE',chest:'CASTBUBBLE',cape:'PASSIVE_CAPE_MARTLOCK'}},b:{wildstaff:{chest:'LIFESAVIOR'},enigmatic:{head:'SUMMONER_CD_REDUCTION'},heavy_mace:{cape:'PASSIVE_CAPE_MARTLOCK'}}};
// Ambience: 50 for a full clap team, 60 for brawl, plus what the links between its cards add or take away. The better one attacks first.
// Checked on 127 real teams: a point predicted here was worth 0.96 real ones, but the game also has links this list does not know.
const AMBIENCE=(()=>{const nm=n=>n.toLowerCase().replace(/[^a-z0-9]/g,''),D=LINKS.map(t=>({...t,p:new Set(t.p),tag:t.tag&&new Set(t.tag),ct:t.ct&&new Set(t.ct)}));
return(st,names)=>{const T=names.map(nm),has=new Set(T),out=[];for(const t of D){const on=T.map((n,i)=>t.p.has(n)?i:-1).filter(i=>i>=0);
 if(t.min&&on.length<t.min)continue;if(t.keys.length&&!(t.any?t.keys.some(k=>has.has(k)):t.keys.every(k=>has.has(k))))continue;if(t.tag&&!T.some(n=>t.tag.has(n)))continue;
 const n=t.c==='once'?1:Math.min(t.max,t.c==='per-tag'?T.filter(x=>t.ct.has(x)).length:on.length);if(!n)continue;
 const k=on.length||1,each=t.i*n/k,step=t.up?each<2?3:each<3?6:9:each<3?3:6;out.push([(t.up?1:-1)*step*Math.min(k,3),on.length?on:T.map((x,i)=>t.keys.includes(x)?i:-1).filter(i=>i>=0)])}
 return{v:Math.max(0,Math.min(100,(st[0]==='b'?60:50)+out.reduce((a,x)=>a+x[0],0))),out}}})();
