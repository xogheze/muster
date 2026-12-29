// Simulation engine: a Bayesian win model trained on real battles, played against real opponent lineups.
const SIM=(()=>{
const A='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz',sig=z=>1/(1+Math.exp(-z)),ND=ENG.nd+1;
const dec=s=>{const b=atob(s),n=b.length/2,o=new Float32Array(n);for(let i=0;i<n;i++){let v=b.charCodeAt(2*i)|b.charCodeAt(2*i+1)<<8;if(v>32767)v-=65536;o[i]=v/5000}return o};
const KI={c:new Map(ENG.k.c.map((k,i)=>[k,i])),b:new Map(ENG.k.b.map((k,i)=>[k,i]))},FI={c:new Map(ENG.f.c.map((k,i)=>[k,i])),b:new Map(ENG.f.b.map((k,i)=>[k,i]))},SZ={c:4*ENG.k.c.length+ENG.f.c.length+1,b:4*ENG.k.b.length+ENG.f.b.length+1};
const M={cc:dec(ENG.m.cc),bb:dec(ENG.m.bb),cb:dec(ENG.m.cb)},P={cc:1+SZ.c,bb:1+SZ.b,cb:2+SZ.c+SZ.b};
const RO=['tank','heal','support','dps'],form=c=>{const f=[0,0,0,0];for(const k in c)if(c[k]){const i=RO.indexOf(k.split(':')[0]);if(i>=0)f[i]+=c[k]}return f.join('-')};
// sparse features of a team: weapon counts, 1st/2nd/3rd copy flags, formation, average rating
const feat=(s,c,r)=>{const n=ENG.k[s].length,o=[];for(const k in c){const i=KI[s].get(k),v=c[k];if(i==null||!v)continue;o.push([i,v]);for(let q=1;q<=3&&q<=v;q++)o.push([q*n+i,1])}const f=FI[s].get(form(c));if(f!=null)o.push([4*n+f,1]);o.push([SZ[s]-1,r-80]);return o};
const off=(m,s)=>m==='cb'?(s==='c'?2:2+SZ.c):1,sgn=(m,s)=>m==='cb'&&s==='b'?-1:1;
const MUD={};for(const [m,s] of [['cc','c'],['bb','b'],['cb','c'],['cb','b']]){const a=new Float32Array(ND);for(let d=0;d<ND;d++){let t=0;for(let i=0;i<SZ[s];i++)t+=ENG.mu[s][i]*M[m][d*P[m]+off(m,s)+i];a[d]=t}MUD[m+s]=a}
const dots=(m,s,x,one)=>{const a=new Float32Array(one||ND),o=off(m,s),w=M[m];for(let d=0;d<a.length;d++){let t=-MUD[m+s][d];const b=d*P[m]+o;for(const [i,v] of x)t+=w[b+i]*v;a[d]=t}return a};
const mu=(a,b)=>a===b?a+b:'cb';
let CT=0;const PC={};
function pool(band,s,o){const key=band+s+o;if(PC[key])return PC[key];const m=mu(s,o),L=ENG.pool[band][o].split(';').map(t=>{const r=+t.slice(20),c={};for(let i=0;i<20;i++){const k=ENG.k[o][A.indexOf(t[i])];c[k]=(c[k]||0)+1}return{c,r}});
 const D=L.map(t=>dots(m,o,feat(o,t.c,t.r)));return PC[key]={n:L.length,D}}
// chance of a team against one style, for every draw of the model (index 0 is the central estimate)
function vs(band,s,o,x,bonus=0,only0){const m=mu(s,o),p=pool(band,s,o),a=dots(m,s,x,only0),r=new Float32Array(only0||ND);CT+=p.n*r.length;for(let d=0;d<r.length;d++){let t=0;const ic=m==='cb'?M.cb[d*P.cb]*3*(s==='c'?1:-1):0;for(const q of p.D)t+=sig(ic+a[d]-q[d]+bonus);r[d]=t/p.n}return r}
const bandOf=e=>Math.max(0,Math.min(ENG.bands.length-2,ENG.bands.findIndex((b,i)=>e>=b&&e<ENG.bands[i+1])));
function sim(band,s,c,r,share=ENG.mix[band],bonus={c:0,b:0}){const x=feat(s,c,r),a=vs(band,s,'c',x,bonus.c),b=vs(band,s,'b',x,bonus.b),t=a.map((v,i)=>share*v+(1-share)*b[i]),q=[...t.slice(1)].sort((x,y)=>x-y),n=q.length;return{c:a[0],b:b[0],p:t[0],lo:q[Math.floor(n*.1)],hi:q[Math.ceil(n*.9)-1],t,n:ENG.nd*(pool(band,s,'c').n+pool(band,s,'b').n)}}
const quick=(band,s,c,r,share,bonus)=>{const x=feat(s,c,r);return share*vs(band,s,'c',x,bonus?.c,1)[0]+(1-share)*vs(band,s,'b',x,bonus?.b,1)[0]};
// cautious value for the search: mean minus one standard deviation over a few versions of the model
const safe=(band,s,c,r,share)=>{const x=feat(s,c,r),a=vs(band,s,'c',x,0,17),b=vs(band,s,'b',x,0,17);let t=0,q=0;for(let i=1;i<17;i++){const v=share*a[i]+(1-share)*b[i];t+=v;q+=v*v}t/=16;return t-Math.sqrt(Math.max(0,q/16-t*t))};
// straight duel of two teams, central estimate
const duel=(s,c,r,o,k,r2)=>{const m=mu(s,o),a=dots(m,s,feat(s,c,r))[0],b=dots(m,o,feat(o,k,r2))[0];return sig((m==='cb'?M.cb[0]*3*(s==='c'?1:-1):0)+a-b)};
const AV={},avg=b=>AV[b]??=(()=>{let t=0,n=0;for(const o of 'cb')for(const x of ENG.pool[b][o].split(';')){t+=+x.slice(20);n++}return t/n})();
const better=(a,b)=>{let n=0;for(let d=1;d<ND;d++)n+=a.t[d]>b.t[d];return n/(ND-1)};
return{safe,avg,count:()=>CT,sim,quick,duel,better,bandOf,form,ok:(s,k)=>KI[s].has(k)}})();
