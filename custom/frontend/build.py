"""Rebuild the two New API rc.53 chunk overrides from the local catalog."""
from pathlib import Path
import json
import subprocess

D = Path(__file__).resolve().parent
s = (D/'rc53/68983.98c3cdd15d.js').read_text(encoding='utf-8')
z = (D/'rc53/8279.711f9b6d48.js').read_text(encoding='utf-8')
catalog = json.loads((D.parent/'catalog.json').read_bytes())
desc = catalog['descriptions']
pl = {'data': catalog['models']}
med = [name for name in catalog['order'] if any(
    m['model_name'] == name and 'medical' in m['enable_groups'] for m in pl['data']
)]

def swap(x,b,c):
 assert x.count(b)==1,b
 return x.replace(b,c)
def dumps(o):return json.dumps(o,ensure_ascii=False,separators=(',',':'))
def build():
 names=dumps(desc)
 selector="""function el(e){const labels=LABELS;let{options:t,value:a,onValueChange:r,placeholder:i,disabled:o}=e;
 if(t.length){
 let list=t.map(x=>({...x,desc:labels[x.value]||x.desc}));
 for(const value of ['medical','internal'])if(!list.some(x=>x.value===value))
 list.push({value,label:'🔒 '+value,desc:labels[value]+' · 需联系管理员授权',locked:true});
 const order=Object.keys(labels);
 t=list.sort((a,b)=>(order.indexOf(a.value)+7)%7-(order.indexOf(b.value)+7)%7);
 }
 let """.replace('LABELS',names)
 key=swap(s,'function el(e){let{options:t,value:a,onValueChange:r,placeholder:i,disabled:o}=e,',selector)
 key=swap(key,'group:e?"auto":""','group:e?"auto":"default"')
 key=swap(key,'onSelect:()=>{r(e.value),c(!1),p("")}', 'disabled:!!e.locked,title:e.locked?"当前账号暂无权限，请联系管理员授权":void 0,onSelect:()=>{if(!e.locked){r(e.value);c(!1);p("")}}')
 key=swap(key,'(0,s.jsx)(es.wI,{ratio:e.ratio,isAuto:t,shouldReduceMotion:x})','e.locked?(0,s.jsx)("span",{className:"text-xs text-muted-foreground",children:"需要授权"}):(0,s.jsx)(es.wI,{ratio:e.ratio,isAuto:t,shouldReduceMotion:x})')
 preview=[dict(next(x for x in pl['data'] if x['model_name']==n),enable_groups=['medical']) for n in med]
 square="""(function useSquare(raw){
 return (0,l.useMemo)(()=>{
 if(!raw.models?.length||raw.usableGroup?.medical||raw.usableGroup?.internal)return raw;
 const existing=new Set(raw.models.map(m=>m.model_name));
 const items=PREVIEW.filter(m=>!existing.has(m.model_name));
 const ratio={...raw.groupRatio,medical:1};
 const extra=items.map(m=>{
 const vendor=raw.vendors.find(v=>v.id===m.vendor_id);
 return {...m,key:m.model_name,vendor_name:vendor?.name||"OpenAI",vendor_icon:vendor?.icon||"OpenAI",description:"🔒 需要授权 · 请联系管理员。"+m.description,group_ratio:ratio};
 });
 const modelOrder={...raw.modelOrder,recommended:[...(raw.modelOrder?.recommended||[]),...extra.map(m=>m.key)]};
 return {...raw,models:[...raw.models,...extra],modelOrder,groupRatio:ratio,usableGroup:{...raw.usableGroup,medical:"医疗专用 · 需要授权"}};
 },[raw.models,raw.modelOrder,raw.groupRatio,raw.usableGroup])
 })((0,ei.y)())""".replace("PREVIEW",dumps(preview))
 price=swap(z,'usdExchangeRate:b}=(0,ei.y)(),','usdExchangeRate:b}='+square+',')
 output='if(document.querySelector(\'script[src*="index.b8a8158928.js"]\')){\n'+key+'\n;'+price+'\n}'
 return output.encode('utf-8')

if __name__ == '__main__':
 data=build()
 subprocess.run(['node','--check'],input=data,check=True)
 (D/'groups.js').write_bytes(data)
