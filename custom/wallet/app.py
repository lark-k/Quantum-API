import os,io,re,time,json,secrets,decimal,threading
import psycopg2 as pg,redis,requests
from psycopg2.extras import RealDictCursor
from flask import Flask,request,jsonify,Response
from PIL import Image,ImageOps
from contextlib import closing
app=Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=3*1024**2,MAX_FORM_PARTS=16,MAX_FORM_MEMORY_SIZE=256*1024)
Image.MAX_IMAGE_PIXELS=18000000
origin="https://192.0.2.10"
upstream="http://127.0.0.1:13000/api/"
env=os.environ
def db():
 return pg.connect(host=env["db"],dbname="newapi",user="na_receipts",password=env["DB_SECRET"],connect_timeout=3,cursor_factory=RealDictCursor)
def invalidate(c):
 c.execute('select id,uid from orders where dirty order by reviewed limit 30 for update skip locked')
 rows=c.fetchall()
 if not rows:return
 client=redis.Redis(host=env['cache'],username='na_receipts',password=env['CACHE_SECRET'],socket_timeout=2,socket_connect_timeout=2)
 try:
  for r in rows:
   client.delete('user:'+str(r['uid']))
   c.execute('update orders set dirty=false where id=%s',(r['id'],))
 finally:client.close()
def sync():
 try:
  with closing(db()) as d,d,d.cursor() as c:invalidate(c)
  return True
 except Exception:
  app.logger.error('Balance cache refresh pending');return False
def retry():
 while True:
  time.sleep(30)
  try:
   with closing(db()) as d,d,d.cursor() as c:c.execute("update orders set state='expired' where state='open' and created<=%s",(int(time.time())-1800,))
   client=redis.Redis(host=env['cache'],username='na_receipts',password=env['CACHE_SECRET'],socket_timeout=3,socket_connect_timeout=2)
   try:client.ping()
   finally:client.close()
   sync()
  except Exception:
   app.logger.error("Storage unavailable; reloading service dependencies")
   import signal
   os.kill(os.getppid(),signal.SIGTERM)
   return
if os.getenv('NA_LIVE')=='yes':threading.Thread(target=retry,daemon=True).start()
class Bad(Exception):pass
def check(ok,msg='请求无效'):
 if not ok:raise Bad(msg)
@app.after_request
def headers(r):
 r.headers.update({'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"})
 return r
def upstream_call(path,auth):
 s=requests.Session();s.trust_env=False
 with s:
  r=s.get(upstream+path,headers={'Authorization':auth,'X-Real-IP':request.remote_addr,'X-Forwarded-For':request.remote_addr},timeout=6,allow_redirects=False)
  check(r.status_code==200,'登录已过期或访问过于频繁，请刷新后再试')
  data=r.json();check(data.get('success'),'请刷新页面后重新登录')
  return data['data']
def image(file,qr=False):
 check(file and file.filename,'请选择图片')
 try:
  im=Image.open(file.stream,formats=['JPEG','PNG','WEBP'])
  check(im.width*im.height<=16000000 and min(im.size)>=60)
  im=ImageOps.exif_transpose(im)
  im.thumbnail((1500,1500) if qr else (1440,2000))
  rgba=im.convert("RGBA")
  clean=Image.new("RGB",im.size,"white");clean.paste(rgba,mask=rgba.getchannel("A"))
  buf=io.BytesIO();clean.save(buf,'PNG' if qr else 'JPEG',quality=88)
  check(buf.tell()<2400000)
  return buf.getvalue()
 except Exception:raise Bad('图片无效或过大，请换用清晰的 PNG 或 JPG 截图')
def run(c,u,auth):
 uid=int(u['id']);admin=u['role']==100;now=int(time.time())
 f=request.form;action=f.get('action','');oid=f.get('id','');ch=f.get('channel','')
 def one(sql,*args):c.execute(sql,args);return c.fetchone()
 def allrows(sql,*args):c.execute(sql,args);return c.fetchall()
 def audit(detail=''):c.execute('insert into events values(now(),%s,%s,%s,%s)',(uid,action,oid[:45],detail))
 def configuration():
  return {x['k']:x['v'] for x in allrows('select * from config')}
 def active():
  st=upstream_call('status',auth)
  check(upstream_call('user/topup/info',auth).get('payment_compliance_confirmed'),'当前充值合规确认未完成')
  check(st['quota_display_type']=='CNY' and st['quota_per_unit']==500000 and str(st['usd_exchange_rate'])=='7.3','计费换算已变化，已暂停该操作，请联系管理员')
 c.execute("update orders set state='expired' where state='open' and created<=%s",(now-1800,))
 if action=='list':
  managed=admin and f.get('mode')=='admin'
  cfg=configuration()
  result=dict(admin=admin,user=u['username'],uid=uid,balance=round(u['quota']*7.3/500000,4),contact=cfg['contact'],version=cfg['version'],now=now,
    channels=allrows("select k,enabled,image is not null as stored,ver from channels order by k desc"),
    tiers=allrows("select * from tiers order by price"))
  where='true' if managed else 'uid=%s';args=[] if managed else [uid]
  state=f.get('state','')
  if state:
   check(state in ('open','pending','approved','rejected','expired','cancelled'))
   where+=' and state=%s';args.append(state)
  term=f.get('search','').strip()[:72]
  if term:
   where+=' and (id=%s or uname=%s or ref=%s)';args.extend([term]*3)
  offset=int(f.get('page') or 0)*20;check(0<=offset<=1000000)
  result['total']=one('select count(*) n from orders where '+where,*args)['n']
  result['rows']=allrows('select id,uid,uname,channel,price,face,state,created,submitted,paid,ref,proof is not null as proof,reviewed,reviewer,reason,dirty from orders where '+where+' order by created desc,id limit 20 offset %s',*args,offset)
  result['current']=one("select id,price,face,channel,created from orders where uid=%s and state='open'",uid)
  if managed:
   today=(now+28800)//86400*86400-28800
   result['stats']=one("""select count(*) filter(where state='pending') pending,
    count(*) filter(where state='approved') approved,
    coalesce(sum(price) filter(where state='approved'),0)::bigint income,
    coalesce(sum(face) filter(where state='approved'),0)::bigint credited,
    coalesce(sum(price) filter(where state='approved' and reviewed>=%s),0)::bigint today from orders""",today)
  return result
 if action=='proof':
  r=one("select proof from orders where id=%s and (uid=%s or %s)",oid,uid,admin)
  check(r and r['proof'],'无凭证');return Response(bytes(r['proof']),mimetype='image/jpeg')
 if action=='qr':
  if admin and not oid:r=one("select image from channels where k=%s",ch)
  else:r=one("select image from channels c join orders o on c.k=o.channel and o.ver=c.ver where o.uid=%s and o.id=%s and o.state='open' and c.enabled",uid,oid)
  check(r and r['image'],'该收款码已停用或订单已过期');return Response(bytes(r['image']),mimetype='image/png')
 if action in ('settings','channel','approve','reject'):check(admin,'权限不足')
 if action in ('channel','settings','create'):
  version=one("select v from config where k='version' for update")['v']
  check(version==f.get('version'),'设置已更新，请刷新')
  if action!='create':c.execute("update config set v=(v::int+1)::text where k='version'")
 if action=='settings':
  tiers=json.loads(f.get('tiers','[]'));contact=f.get('contact','').strip()
  check(len(contact)<=120 and isinstance(tiers,list) and 1<=len(tiers)<=10)
  c.execute('delete from tiers')
  for p,v in tiers:
   check(type(p)==type(v)==int and 100<=p<=100000 and p<=v<=2*p,'每档限 1 至 1000 元，到账额应在售价的 1 至 2 倍之间')
   c.execute('insert into tiers values(%s,%s)',(p,v))
  c.execute("update config set v=%s where k='contact'",(contact,));audit(json.dumps(tiers))
 elif action=='channel':
  check(ch in ('wx','ali'))
  r=one('select * from channels where k=%s for update',ch)
  operation=f.get('op')
  check(operation in ('upload','on','off'))
  if operation=='upload':
   img=image(request.files.get('file'),True)
   c.execute('update channels set image=%s,enabled=false,ver=ver+1 where k=%s',(img,ch))
  else:
   check(r['image'],'请先上传收款码')
   c.execute('update channels set enabled=%s where k=%s',(operation=='on',ch))
  if operation!='on':c.execute("update orders set state='cancelled',reason='收款渠道调整，请联系客服核对已付订单' where channel=%s and state='open'",(ch,))
  audit(ch+' '+operation)
 elif action=='create':
  check(not admin,'超级管理员不可自审自充')
  active()
  key=f.get('key','');check(re.fullmatch('[0-9a-f-]{32,36}',key))
  old=one('select id from orders where uid=%s and clientkey=%s',uid,key)
  if old:return dict(id=old['id'])
  check(not one("select 1 from orders where uid=%s and state='open'",uid),'已有未付款订单')
  check(one("select count(*) n from orders where uid=%s and created>%s",uid,now-3600)['n']<12,'下单过于频繁')
  check(one("select count(*) n from orders where uid=%s and state='pending'",uid)['n']<3,'请等待已有订单审核')
  tier=one('select * from tiers where price=%s',int(f['price']))
  chan=one('select ver from channels where k=%s and enabled and image is not null',ch)
  check(tier and chan,'该渠道尚未开放或档位已变更')
  oid='CZ'+time.strftime('%y%m%d',time.gmtime(now+28800))+secrets.token_hex(6).upper()
  c.execute("""insert into orders(id,uid,uname,channel,ver,price,face,quota,state,created,clientkey)
    values(%s,%s,%s,%s,%s,%s,%s,%s,'open',%s,%s)""",(oid,uid,u['username'],ch,chan['ver'],tier['price'],tier['face'],(tier['face']*50000+36)//73,now,key))
  audit();return dict(id=oid)
 elif action in ('cancel','submit','approve','reject'):
  r=one("select * from orders where id=%s and (uid=%s or %s) for update",oid,uid,admin)
  check(r,'找不到订单')
  if action in ('submit','cancel'):
   check(uid==r['uid'] and r['state']=='open' and r['created']>now-1800,'订单已提交或已过期，请查记录')
   if action=='cancel':
    c.execute("update orders set state='cancelled' where id=%s",(oid,))
   else:
    ref=f.get('ref','').strip().upper()
    check(re.fullmatch('[A-Z0-9]{12,64}',ref),'请填写完整交易流水号，限 12 至 64 位数字或字母')
    paid=int(f['paid']);check(r['created']-90<=paid<=now+60,'请检查付款时间')
    proof=image(request.files['file']) if request.files.get('file') else None
    c.execute("update orders set state='pending',ref=%s,paid=%s,submitted=%s,proof=%s where id=%s",(ref,paid,now,proof,oid))
  else:
   check(r['state']=='pending','已处理，请刷新列表')
   check(uid!=r['uid'],'不能审核自己的订单')
   why=f.get('reason','').strip()[:160]
   if action=='approve':
    active();check(f.get('confirm')==r['id'] and int(f['amount'])==r['price'],'实收金额不符')
   else:check(why,'请填写驳回原因')
   c.execute('update orders set state=%s,reviewer=%s,reviewed=%s,reason=%s where id=%s',('approved' if action=='approve' else 'rejected',uid,now,why,oid))
  audit()
 else:raise Bad('操作无效')
 return {}
@app.post('/receipts/api')
def api():
 try:
  check(request.headers.get('Origin')==origin and request.headers.get('X-Wallet')=='1')
  auth=request.headers.get('Authorization','')
  check(auth.startswith('Bearer '),'请先登录')
  u=upstream_call('user/self',auth)
  check(u['status']==1 and u['id']>0,'账号不可用')
  with closing(db()) as d,d,d.cursor() as c:res=run(c,u,auth)
  if isinstance(res,Response):return res
  if request.form.get('action')=='approve':res['synced']=sync()
  return jsonify(ok=True,**res)
 except Bad as e:return jsonify(ok=False,error=str(e)),400
 except pg.errors.UniqueViolation:return jsonify(ok=False,error='流水号、订单或档位重复，请核对记录'),409
 except (ValueError,TypeError,KeyError):return jsonify(ok=False,error='请检查输入内容'),400
 except Exception as e:
  app.logger.error('Receipt action failed: %s',type(e).__name__)
  return jsonify(ok=False,error='暂时无法处理，请刷新记录确认状态后再试'),503
@app.get('/receipts/health')
def health():
 with closing(db()) as d,d,d.cursor() as c:c.execute('select k from channels')
 return 'ready'
