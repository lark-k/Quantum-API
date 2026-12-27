(()=>{
'use strict';
if(window.top!==window||window.__naReceiptUI)return;window.__naReceiptUI=true;
let token='',me=null,dlg,box,tab='buy',data,version=0,page=0,state='',search='',selected=0,channel='',locked=false,urls=[],timer;
const xhr=XMLHttpRequest.prototype,open=xhr.open,set=xhr.setRequestHeader,tracked=new WeakMap();
let epoch=0;
function reset(){
 epoch++;token='';me=null;data=null;
 document.querySelectorAll('[data-receipt-entry]').forEach(x=>x.remove());
 document.querySelectorAll('[data-receipt-hidden]').forEach(x=>{x.style.display='';delete x.dataset.receiptHidden});
 if(dlg?.open)dlg.close()
}
async function identify(user,bearer){
 const seq=++epoch;
 if(!user?.id||user.role==null){
  const res=await fetch('/api/user/self',{headers:{Authorization:bearer},redirect:'error',cache:'no-store'});
  if(!res.ok)return;
  user=(await res.json()).data
 }
 if(seq!==epoch||!user?.id)return;
 const admin=user.role===100;
 if(me&&(me.id!==user.id||admin!==me.admin))reset();
 token=bearer;me={id:user.id,admin};mount()
}
xhr.open=function(m,url,...rest){
 const u=new URL(url,location.href);
 tracked.delete(this);
 if(u.origin===location.origin){
  const path=u.pathname;
  if(['/api/user/auth/logout','/api/user/logout','/api/user/login','/api/user/register'].includes(path))reset();
  const self=path==='/api/user/self'&&String(m).toUpperCase()==='GET';
  if(self||/^\/api\/user\/(auth\/refresh|login(?:\/verify)?|passkey\/login\/finish|register)$/.test(path)){
   const auth={seq:epoch};tracked.set(this,auth);
   this.addEventListener('load',()=>{
    if(tracked.get(this)!==auth||auth.seq!==epoch)return;
    try{
     const x=this.responseType==='json'?this.response:JSON.parse(this.responseText);
     if(!x?.success)return;
     if(self&&auth.bearer&&x.data?.id)identify(x.data,auth.bearer).catch(()=>{});
     else if(x.data?.access_token)identify(x.data.user,'Bearer '+x.data.access_token).catch(()=>{})
    }catch{}
   },{once:true})
  }
 }
 return open.call(this,m,url,...rest)
};
















xhr.setRequestHeader=function(k,v){const a=tracked.get(this);if(a&&k.toLowerCase()==='authorization'&&/^Bearer /i.test(v))a.bearer=v;return set.call(this,k,v)};
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const money=n=>'¥'+(n/100).toFixed(2);
const date=t=>t?new Date(t*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'';
const names={wx:'微信支付',ali:'支付宝'},states={open:'待付款',pending:'待审核',approved:'已到账',rejected:'已驳回',cancelled:'已取消',expired:'已过期'};
const admin=()=>['review','settings','all'].includes(tab);
const $=s=>box.querySelector(s);
const btn=(action,text,id='',style='')=>'<button type="button" data-do="'+action+'" data-id="'+esc(id)+'" class="'+style+'">'+text+'</button>';
async function request(action,params={},img=false){
 const f=new FormData;f.set('action',action);
 for(const [k,v] of Object.entries(params))if(v!==undefined)f.set(k,v);
 const r=await fetch('/receipts/api',{method:'POST',headers:{'Authorization':token,'X-Wallet':'1'},body:f,redirect:'error',cache:'no-store'});
 if(img&&r.ok){const src=URL.createObjectURL(await r.blob());urls.push(src);return src}
 let out;try{out=await r.json()}catch{throw Error(r.status===429?'操作过于频繁，请稍后再试':'请求失败，请刷新后检查订单')}
 if(!out.ok)throw Error(out.error||'操作未完成');return out
}
const paths={
 admin:'M3 5h18v14H3z M3 10h18 M7 15h3 M15 15h2',
 buy:'M3 8V6a2 2 0 0 1 2-2h4M15 4h4a2 2 0 0 1 2 2v2M3 16v2a2 2 0 0 0 2 2h4M15 20h4a2 2 0 0 0 2-2v-2M7 12h10M12 7v10',
 orders:'M3 11a9 9 0 1 1 2 7M3 4v7h6M12 7v5l3 2',
 close:'M6 6l12 12M6 18L18 6'
};
const icon=k=>'<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"><path d="'+paths[k]+'"/></svg>';
function entry(id,title,base){
 const b=document.createElement('button');b.type='button';b.dataset.receiptEntry=id;
 b.className=base?.className||'border rounded-md px-3 py-2 text-sm inline-flex items-center gap-2 hover:bg-muted';
 b.style.cursor='pointer';b.setAttribute('aria-haspopup','dialog');b.title=title;
 const review=id==='admin'||id==='manage';
 b.innerHTML=icon(review?'admin':id)+'<span>'+title+'</span>';
 b.onclick=e=>{e.preventDefault();e.stopPropagation();launch(review?'review':id)};
 return b
}
function highlight(){
 for(const b of document.querySelectorAll('button[data-receipt-entry=admin]'))b.toggleAttribute('data-active',!!dlg?.open&&admin())
}
function mount(){
 if(!document.body||!me||/^\/sign-(in|up)/.test(location.pathname))return;
 if(me.admin)for(const link of document.querySelectorAll('a[href="/redemption-codes"]')){
  const item=link.closest('li');
  if(!item||item.parentNode.querySelector('[data-receipt-entry=admin]'))continue;
  const li=item.cloneNode(false);li.removeAttribute('id');li.dataset.receiptEntry='nav';
  const b=entry('admin','充值管理',link);
  for(const k of ['slot','sidebar','size'])if(link.dataset[k])b.dataset[k]=link.dataset[k];
  li.append(b);item.after(li);highlight()
 }
 if(location.pathname.replace(/\/$/,'')!=='/wallet'||document.querySelector('[data-receipt-entry=wallet]'))return;
 const notice=[...document.querySelectorAll('main [data-slot="alert-description"]')].find(x=>x.textContent.includes('尚未启用在线充值'));
 const hist=[...document.querySelectorAll('main button')].find(x=>x.textContent.trim()==='订单历史');
 if(!notice&&!hist)return;
 const row=document.createElement('div');row.dataset.receiptEntry='wallet';
 row.className='flex flex-wrap items-center gap-2';
 const label=document.createElement('div');label.className='text-sm font-medium';label.style.flex='1 0 145px';
 label.innerHTML='扫码充值<div class="text-muted-foreground text-xs font-normal" style="margin-top:4px">付款后提交流水号，审核通过后到账</div>';
 row.append(label,entry('buy','余额充值',hist),entry('orders','充值记录',hist));
 if(me.admin)row.append(entry('manage','充值管理',hist));
 if(notice){
  const alert=notice.closest('[role=alert],[data-slot=alert]')||notice;
  alert.dataset.receiptHidden='';alert.style.display='none';alert.before(row)
 }else (hist.closest('[data-slot="card-content"]')||hist.parentNode).append(row)
}


















addEventListener('DOMContentLoaded',()=>{mount();let pending=false;new MutationObserver(()=>{if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;mount()})}}).observe(document.body,{childList:true,subtree:true})});
function clean(){clearInterval(timer);urls.forEach(u=>URL.revokeObjectURL(u));urls=[]}
function launch(to){
 if(!dlg){
 const host=document.createElement('div');document.body.append(host);box=host.attachShadow({mode:'closed'});
 box.innerHTML='<style>'+
`*{box-sizing:border-box}
dialog{color:var(--foreground);background:var(--background);width:min(760px,95vw);max-width:95vw;max-height:92dvh;padding:0;border:1px solid var(--border);border-radius:calc(var(--radius) + 4px);box-shadow:0 12px 48px #0002;margin:auto;font:inherit;font-size:14px;line-height:1.55;--tint:color-mix(in srgb,var(--primary) 10%,var(--background))}
dialog::backdrop{background:rgb(0 0 0/.45)}
header{position:sticky;top:0;background:var(--background);padding:18px 22px 0;z-index:3;border-bottom:1px solid var(--border)}
main{padding:20px 22px}
h2,h3,p{margin:0 0 8px}h2{font-size:18px;margin:0}h3{font-size:15px}h2,h3,b,strong{font-weight:600}
small,.muted{display:block;color:var(--muted-foreground);font-size:13px}
button,input,select{border:1px solid var(--border);border-radius:calc(var(--radius) - 4px);padding:7px 12px;background:var(--background);color:inherit;font:inherit;min-width:0;max-width:100%}
input{width:100%}input[type=file]{font-size:13px}
button{cursor:pointer;font-weight:500;transition:background .15s}
button:hover{background:var(--muted)}
:focus-visible{outline:2px solid var(--primary);outline-offset:1px}
button.sel{background:var(--tint);border-color:var(--primary);color:var(--primary)}
button:disabled{opacity:.55;cursor:wait}
.primary,.primary:hover{background:var(--primary);color:var(--primary-foreground);border-color:var(--primary)}.primary:hover{opacity:.9}
.danger,.rejected{color:var(--destructive)}
.row,nav{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.spread{justify-content:space-between}.row:empty{display:none}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:10px}
article{border:1px solid var(--border);border-radius:var(--radius);padding:16px;margin-bottom:14px;overflow-wrap:anywhere}
article.grid{padding:0;gap:0}article.grid>div{padding:14px 16px;border-left:1px solid var(--border)}article.grid>div:first-child{border:0}
nav{margin-top:10px;gap:20px}nav button{border-radius:0;border:0;border-bottom:2px solid transparent;white-space:nowrap;padding:9px 2px;color:var(--muted-foreground)}nav button.sel,nav button:hover{background:transparent;color:var(--foreground)}nav button:hover{color:var(--primary)}
button[data-do=close]{display:grid;place-items:center;border:0;padding:7px;color:var(--muted-foreground)}
strong{font-size:19px;display:block;font-variant-numeric:tabular-nums}
label{display:block;margin:12px 0}label input{margin-top:6px}
img{display:block;width:min(100%,340px);max-height:52vh;object-fit:contain;margin:12px auto}img.zoom{width:100%;max-height:none}
#msg:not(:empty){padding:9px 12px;background:var(--tint);border-radius:10px;margin-bottom:10px}
.line{display:grid;grid-template-columns:1fr 1fr auto;gap:8px;margin-bottom:6px}
.tag{background:var(--muted);padding:3px 9px;border-radius:99px;font-size:12px}.approved{background:#10b98119;color:color-mix(in srgb,#10b981 65%,var(--foreground))}.pending{background:var(--tint);color:var(--primary)}
.code{font-family:var(--font-mono,monospace);word-break:break-all;font-size:13px}.filter input{flex:1;min-width:125px}.filter{margin:14px 0}
.empty{text-align:center;padding:36px 10px;color:var(--muted-foreground);background:color-mix(in srgb,var(--muted) 35%,transparent)}
@media(max-width:620px){main,header{padding:14px}header{padding-bottom:0}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}article{padding:12px}article.grid>div:nth-child(3){border-left:0}article.grid>div:nth-child(n+3){border-top:1px solid var(--border)}nav{gap:16px}input,select{font-size:16px}.filter input{flex-basis:100%;order:-1}.filter select{flex:1}}`+
 '</style><dialog aria-label="账户充值"><header><div class="row spread"><h2>账户充值</h2>'+'<button type="button" data-do="close" aria-label="关闭">'+icon('close')+'</button>'+'</div><nav></nav></header><main><div role="status" id="msg"></div><section></section></main></dialog>';
 dlg=$('dialog');dlg.addEventListener('close',()=>{highlight();clean();version++;$('section').innerHTML=''});box.addEventListener('click',handle)
 }
 if(!dlg.open)dlg.showModal();switchTab(to)
}
function switchTab(to){tab=to;page=0;state=to==='review'?'pending':'';search='';load()}
function notify(s){$('#msg').textContent=s;dlg.scrollTop=0}
async function load(note=''){
 highlight();dlg.setAttribute('aria-label',$('h2').textContent=admin()?'充值管理':'账户充值'); const v=++version;clean();notify(note);$('section').innerHTML='<p>正在读取…</p>';
 $('nav').innerHTML=Object.entries(admin()?{review:'待审核',all:'全部订单',settings:'收款设置'}:{buy:'余额充值',orders:'充值记录'}).map(([k,title])=>btn('tab',title,k,k===tab?'sel':'')).join('');
 try{
 const out=await request('list',{mode:admin()?'admin':'self',state,page,search});if(v!==version)return;
 if(out.uid!==me.id)throw Error('身份已变化，请刷新页面');
 data=out;$('h2').textContent=admin()?'充值管理':'账户充值';
 $('section').innerHTML=tab==='buy'?buy():tab==='settings'?settings():records();
 dlg.scrollTop=0;
 for(const im of box.querySelectorAll('img[data-qr]')){const src=await request('qr',{id:im.dataset.id,channel:im.dataset.qr},true);if(v===version)im.src=src}
 }catch(e){if(v===version){notify(e.message);$('section').innerHTML=btn('refresh','重新加载')}}
}
function buy(){
 const r=data.current;
 const contact=data.contact?'<p>联系客服　'+esc(data.contact)+'</p>':'';
 if(r){
 const end=r.created+1800-data.now+Date.now()/1000;
 timer=setInterval(()=>{const n=Math.ceil(end-Date.now()/1000);if(n<=0){clearInterval(timer);load('订单已过期。如已付款请联系客服，不要再次付款。')}else if($('#left'))$('#left').textContent=Math.floor(n/60)+' 分 '+n%60+' 秒'},1000);
 return '<article><div class="row spread"><h3>'+names[r.channel]+'扫码付款</h3><b id="left">请在 30 分钟内提交</b></div><strong>应付 '+money(r.price)+'　审核后到账 '+money(r.face)+'</strong>订单号 <span class="code">'+r.id+'</span><img data-qr="'+r.channel+'" data-id="'+r.id+'" alt="收款码"><p>请核对收款人并支付准确金额，付款备注请填写订单号。已付款请勿取消或重复支付。</p>'+contact+
 '<label>完整交易流水号<input id="ref" autocomplete="off" maxlength="64" placeholder="从支付账单复制交易单号"></label><label>付款时间（设备本地时间）<input id="paid" type="datetime-local" value="'+new Date(Date.now()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16)+'"></label><label>付款截图（可选，建议遮挡无关隐私）<input id="proof" type="file" accept="image/png,image/jpeg,image/webp"></label><div class="row">'+btn('submit','我已付款，提交审核',r.id,'primary')+btn('cancel','取消未付订单',r.id)+'</div></article>'
 }
 const channels=me.admin?[]:data.channels.filter(x=>x.enabled);
 if(!channels.some(x=>x.k===channel))channel=channels[0]?.k||'';
 if(!data.tiers.some(x=>x.price===selected))selected=data.tiers[0]?.price;
 return '<article><small>'+esc(data.user)+'　可用余额</small><strong>¥'+data.balance.toFixed(2)+'</strong></article><article><h3>选择充值金额</h3><div class="grid">'+data.tiers.map(t=>btn('price','<strong>'+money(t.price)+'</strong><small>到账 '+money(t.face)+'</small>',t.price,selected===t.price?'sel':'')).join('')+'</div></article><article><h3>付款方式</h3>'+
 (channels.length?'<div class="row">'+channels.map(c=>btn('ch',names[c.k],c.k,channel===c.k?'sel':'')).join('')+'</div><p style="margin-top:14px">付款后提交流水号，由管理员核实到账。未提交的订单 30 分钟后关闭。</p>'+btn('create','生成付款订单','','primary'):(me.admin?'<p>请在「收款设置」管理渠道。超级管理员不能审核自己的订单。</p>':'<p>扫码充值暂未开放。已有兑换码可在钱包中直接兑换。</p>'))+contact+'</article>'+btn('redeem','返回钱包使用兑换码')
}
function line(p='',v=''){return '<div class="line"><input type="number" step=".01" aria-label="售价" value="'+p+'"><input type="number" step=".01" aria-label="到账额" value="'+v+'">'+btn('remove','移除')+'</div>'}
function settings(){
 return '<article><h3>收款码</h3><small>仅上传获准用于线上经营收款的二维码。上传后先预览，再手动启用。更换或停用将取消该渠道未提交的订单，已提交订单仍可审核。</small></article><div class="grid">'+data.channels.map(c=>'<article><h3>'+names[c.k]+'</h3><span class="tag">'+(c.enabled?'已启用':c.stored?'已停用':'未上传')+'</span>'+(c.stored?'<img alt="收款码预览" data-qr="'+c.k+'">':'')+'<label>选择图片<input type="file" id="'+c.k+'" accept="image/png,image/jpeg,image/webp"></label><div class="row">'+btn('upload','上传',c.k)+(c.stored?btn(c.enabled?'off':'on',c.enabled?'停用':'启用',c.k,'primary'):'')+'</div></article>').join('')+'</div><article><h3>充值档位</h3><div class="line"><span>实付（元）</span><span>到账（元）</span><span>　　　</span></div><div id="lines">'+data.tiers.map(t=>line(t.price/100,t.face/100)).join('')+'</div>'+btn('add','＋ 添加档位')+'<label>客服联系方式（可选）<input id="contact" maxlength="120" value="'+esc(data.contact)+'"></label>'+btn('save','保存档位和联系方式','','primary')+'</article>'
}
function records(){
 const s=data.stats;
 return (s?'<article class="grid">'+[['待审核',s.pending+' 笔'],['今日实收',money(s.today)],['累计实收',money(s.income)],['累计到账',money(s.credited)]].map(([n,v])=>'<div><small>'+n+'</small><strong>'+v+'</strong></div>').join('')+'</article>':'')+
 '<small>仅统计扫码充值订单，时间均为北京时间。'+(s?'审核通过后计入实收。':'如已付款但订单过期，请联系管理员。')+'</small><div class="row filter">'+(tab==='review'?'':'<select id="status" aria-label="状态"><option value="">全部状态</option>'+Object.entries(states).map(([k,v])=>'<option value="'+k+'" '+(state===k?'selected':'')+'>'+v+'</option>').join('')+'</select>')+'<input id="term" placeholder="完整订单号、流水号或用户名" value="'+esc(search)+'">'+btn('filter','查询')+btn('refresh','刷新')+'</div>'+
 (data.rows.map(r=>'<article><div class="row spread"><b>'+names[r.channel]+'　'+money(r.price)+' → '+money(r.face)+'</b><span class="tag '+r.state+'">'+states[r.state]+'</span></div><p class="code">'+r.id+'</p>'+
 (s?'<p>客户 '+esc(r.uname)+'　ID '+r.uid+'</p>':'')+'<small>创建 '+date(r.created)+'</small>'+
 (r.ref?'<p>流水号 <span class="code">'+esc(r.ref)+'</span></p><small>付款 '+date(r.paid)+'　提交 '+date(r.submitted)+'</small>':'')+
 (r.reviewed?'<small>审核 '+date(r.reviewed)+(s?'　审核人 ID '+r.reviewer:'')+'</small>':'')+(r.reason?'<p>'+esc(r.reason)+'</p>':'')+(r.dirty?'<p>已入账，等待余额同步，请勿重复处理。</p>':'')+
 '<div class="row" style="margin-top:10px">'+(r.proof?btn('proof','查看截图',r.id):'')+(s&&r.state==='pending'&&r.uid!==data.uid?btn('approve','核实到账并通过',r.id,'primary')+btn('reject','驳回',r.id,'danger'):'')+(r.state==='open'&&r.uid===data.uid?btn('tab','继续付款','buy'):'')+'</div></article>').join('')||'<article class="empty">暂无匹配的订单</article>')+
 '<div class="row spread">'+(page?btn('prev','上一页'):'')+'共 '+data.total+' 笔'+((page+1)*20<data.total?btn('next','下一页'):'')+'</div>'
}
function cents(x){if(!/^\d+(\.\d{1,2})?$/.test(x))throw Error('请输入有效金额，最多两位小数');return Math.round(Number(x)*100)}
async function handle(e){
 const el=e.target.closest('[data-do]');if(!el||locked)return;
 const {do:act,id}=el.dataset;
 if(act==='close'){dlg.close();return}
 if(act==='tab'){switchTab(id);return}
 if(act==='redeem'){dlg.close();location.href='/wallet';return}
 if(act==='prev'||act==='next'){page+=act==='prev'?-1:1;load();return}
 if(act==='refresh'){load();return}
 if(act==='filter'){page=0;search=$('#term').value;state=tab==='review'?'pending':$('#status').value;load();return}
 if(act==='price'||act==='ch'){if(act==='price')selected=Number(id);else channel=id;$('section').innerHTML=buy();return}
 if(act==='add'){$('#lines').insertAdjacentHTML('beforeend',line());return}
 if(act==='remove'){el.parentElement.remove();return}
 locked=true;el.disabled=true;
 try{
 let msg='操作成功',r;
 if(act==='create'){await request('create',{price:selected,channel,key:crypto.randomUUID(),version:data.version});msg='请核对收款信息'}
 else if(act==='cancel'){if(!confirm('确认尚未付款并取消此订单？'))return;await request('cancel',{id})}
 else if(act==='submit'){
 if($('#proof').files[0]?.size>2900000)throw Error('图片请小于 2.9 MB');await request('submit',{id,ref:$('#ref').value,paid:Math.floor(new Date($('#paid').value).getTime()/1000),file:$('#proof').files[0]});tab='orders';state='';page=0;search='';msg='已提交，请等待管理员审核。无需重复付款。'
 }else if(act==='save'){
 const tiers=[...box.querySelectorAll('#lines .line')].map(x=>[...x.querySelectorAll('input')].map(i=>cents(i.value)));
 if(!confirm('确认更新档位和联系方式？只影响新订单。'))return;
 await request('settings',{version:data.version,tiers:JSON.stringify(tiers),contact:$('#contact').value})
 }else if(['upload','off','on'].includes(act)){
 if(act==='upload'&&!$('#'+id).files[0])throw Error('请先选择收款码图片');
 if($('#'+id).files[0]?.size>2900000)throw Error('图片请小于 2.9 MB');if(!confirm(names[id]+(act==='on'?'：请确认收款人及线上收款授权无误，立即开放？':'：继续将停用该渠道并取消未提交订单，确认继续？')))return;
 await request('channel',{op:act,channel:id,version:data.version,file:act==='upload'?$('#'+id).files[0]:undefined})
 }else if(act==='proof'){
 const card=el.closest('article');if(card.querySelector('img')){card.querySelector('img').remove();el.textContent='查看截图';return}
 const im=document.createElement('img');im.src=await request('proof',{id},true);im.alt='付款截图';im.onclick=()=>im.classList.toggle('zoom');card.append(im);el.textContent='收起截图';return
 }else if(act==='approve'){
 const o=data.rows.find(x=>x.id===id);
 const amount=prompt('请打开'+names[o.channel]+'收款账单核对流水号和付款时间。请填写实际收到的金额（元），不要仅凭截图通过。\n'+o.ref);
 if(!amount)return;
 if(cents(amount)!==o.price)throw Error('实收金额不符');
 if(!confirm('确认已核实 '+money(o.price)+' 到账？将给 '+o.uname+'（ID '+o.uid+'）增加 '+money(o.face)+' 余额。通过后不可撤销。'))return;
 r=await request('approve',{id,confirm:id,amount:cents(amount)});msg=r.synced?'已审核到账':'已入账，余额同步中，请勿重复处理'
 }else if(act==='reject'){const reason=prompt('请输入给客户的驳回原因');if(!reason)return;await request('reject',{id,reason})}
 await load(msg)
 }catch(e){notify(e.message)}finally{locked=false;el.disabled=false}
}
})();
