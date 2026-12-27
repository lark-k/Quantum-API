import ssl,urllib3,json,hmac,os,sys
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
directory=Path(os.environ['CREDENTIALS_DIRECTORY'])
cfg=json.loads((directory/'config').read_bytes())
proxy='https://192.0.2.10:10082'
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.load_verify_locations(str(directory/'proxy.pem'))
pool=urllib3.ProxyManager(proxy,proxy_ssl_context=ctx,proxy_assert_fingerprint=cfg['fingerprint'],
 proxy_headers=urllib3.make_headers(proxy_basic_auth='proxy-user:'+cfg['proxy']),
 cert_reqs='CERT_REQUIRED',maxsize=12)
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args): pass
 def setup(self):
  super().setup()
  self.connection.settimeout(90)
 def do_GET(self):
  if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+cfg['token']).encode()):
   return self.send_error(403)
  if (self.command,self.path) not in [('GET','/v1/models'),('POST','/v1/chat/completions'),('POST','/v1/responses')]:
   return self.send_error(404)
  length=self.headers.get('Content-Length','0')
  if self.headers.get('Transfer-Encoding') or not length.isdecimal() or len(length)>9 or int(length)>33554432:
   return self.send_error(413)
  body=self.rfile.read(int(length))
  if len(body)!=int(length):return self.send_error(400)
  if self.command=='POST':
   try:
    obj=json.loads(body)
    if obj.get('service_tier','auto') not in ('default','auto') or any(t.get('type') not in ('function','custom') for t in obj.get('tools',[])):
     return self.send_error(400,'Standard tier and client tools only')
    if self.path=='/v1/chat/completions' and 'max_tokens' in obj:
     limit=obj.pop('max_tokens')
     if limit is not None:obj.setdefault('max_completion_tokens',limit)
    obj['service_tier']='default'
    body=json.dumps(obj).encode()
    if obj['model'] not in cfg['models']:return self.send_error(403)
   except Exception:return self.send_error(400)
  r=None
  sent=False
  try:
   r=pool.request(self.command,'https://api.openai.com'+self.path,body=body or None,
    headers={'Authorization':'Bearer '+cfg['key'],'Content-Type':'application/json','Accept-Encoding':'identity','Connection':'close'},
    preload_content=False,redirect=False,retries=False,timeout=urllib3.Timeout(connect=12,read=300))
   print('proxy CONNECT',self.path,r.status,flush=True)
   self.send_response(r.status)
   self.send_header('Content-Type',r.headers.get('Content-Type','application/json'))
   self.send_header('Cache-Control','no-store')
   self.send_header('Connection','close')
   self.end_headers()
   sent=True
   for chunk in r.stream(8192):self.wfile.write(chunk)
  except Exception as e:
   print('request stopped',type(e).__name__,flush=True)
   if not sent:self.send_error(502,'Proxy path unavailable')
  finally:
   if r:r.close();r.release_conn()
 do_POST=do_GET
ThreadingHTTPServer(('172.21.0.1',18982),Handler).serve_forever()
