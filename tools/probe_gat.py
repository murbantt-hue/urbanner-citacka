import requests, json
S=requests.Session()
S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
S.get("https://adstransparency.google.com/?region=SK",timeout=30)
base="https://adstransparency.google.com/anji/_/rpc/"
H={"content-type":"application/x-www-form-urlencoded","origin":"https://adstransparency.google.com","referer":"https://adstransparency.google.com/"}
def rpc(name,req):
  r=S.post(base+name+"?authuser=0",data={"f.req":json.dumps(req)},headers=H,timeout=30);return r.json()
def trunc(o):
  if isinstance(o,dict):return {k:trunc(v) for k,v in o.items()}
  if isinstance(o,list):return [trunc(v) for v in o[:3]]
  if isinstance(o,str) and len(o)>90:return o[:90]+'…'
  return o
for body in [{"2":40,"3":{"12":{"1":"alza.sk","2":True}},"7":{"1":1}},{"2":40,"3":{"8":[2703],"12":{"1":"alza.sk","2":True}},"7":{"1":1}},{"2":40,"3":{"8":[2203],"12":{"1":"alza.sk","2":True}},"7":{"1":1}},{"2":40,"3":{"8":[2703],"12":{"1":"nonexistent-xyz-123.sk","2":True}},"7":{"1":1}}]:
  d=rpc("SearchService/SearchCreatives",body)
  print("BODY",json.dumps(body["3"]),"n=",len(d.get("1",[])),"keys",list(d.keys()),{k:(d[k] if k!='1' else '…') for k in d})
print(json.dumps(trunc(rpc("SearchService/SearchCreatives",{"2":3,"3":{"8":[2703],"12":{"1":"notino.sk","2":True}},"7":{"1":1}})),ensure_ascii=False,indent=1)[:6000])
