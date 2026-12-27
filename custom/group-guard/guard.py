from flask import Flask,request,Response,jsonify
import requests
app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=1048576
base='http://127.0.0.1:13000/api/'
def reject(msg,status=403):
 return jsonify(success=False,message=msg),status
@app.route('/api/token/',methods=['PUT','POST','GET'],strict_slashes=False)
def token():
 headers={k:request.headers[k] for k in ['Authorization','New-Api-User','Origin','User-Agent','X-Forwarded-For','X-Real-IP','X-Forwarded-Proto','Cookie','Host','Referer'] if k in request.headers}
 with requests.Session() as s:
  s.trust_env=False
  data=None
  if request.method in ('PUT','POST'):
   data=request.get_json(silent=True)
   if not isinstance(data,dict):return reject('请求格式错误',400)
   if any(k.casefold() in ['group','auto_groups'] and k not in ['group','auto_groups'] for k in data):return reject('分组字段无效',400)
   group=data.get('group')
   if request.method=='POST' and not group:group=data['group']='default'
   if group or data.get('auto_groups'):
    chk=s.get(base+'user/self/groups',headers=headers,allow_redirects=False,timeout=6)
    if not chk.ok:return reject('无法校验当前账号可用分组',chk.status_code)
    result=chk.json()
    if not result.get('success'):return reject('请重新登录')
    allowed=result['data']
    if not isinstance(group,str) or group not in allowed and group!='auto':return reject('当前账号没有该分组权限，请联系管理员')
    extra=data.get('auto_groups') or []
    if not isinstance(extra,list) or not all(isinstance(x,str) and x in allowed for x in extra):return reject('自动分组不可用')
  r=s.request(request.method,base+'token/',headers=headers,params=list(request.args.items(multi=True)),json=data,allow_redirects=False,timeout=12)
  return Response(r.content,status=r.status_code,headers={'Content-Type':r.headers.get('Content-Type','application/json'),'Cache-Control':'no-store'})
