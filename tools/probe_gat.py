import requests, json, re
S=requests.Session()
S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
S.get("https://adstransparency.google.com/?region=SK",timeout=30)
base="https://adstransparency.google.com/anji/_/rpc/"
H={"content-type":"application/x-www-form-urlencoded","origin":"https://adstransparency.google.com","referer":"https://adstransparency.google.com/"}
d=S.post(base+"SearchService/SearchCreatives?authuser=0",data={"f.req":json.dumps({"2":40,"3":{"8":[2703],"12":{"1":"notino.sk","2":True}},"7":{"1":1}})},headers=H,timeout=30).json()
from collections import Counter
print("formats",Counter(c.get("4") for c in d["1"]),"f13",Counter(c.get("13") for c in d["1"]))
seen=set()
for c in d["1"]:
  f=c.get("4")
  if f in seen: continue
  seen.add(f)
  u=c["3"].get("1",{}).get("4") or json.dumps(c["3"])[:200]
  print("FORMAT",f,"keys3",list(c["3"].keys()))
  if isinstance(u,str) and u.startswith("http"):
    t=S.get(u,timeout=30).text
    print("len",len(t));print(t[:1500].replace("\n"," "))
    strs=re.findall(r'"([^"\\]{12,120})"',t)
    print("STRS",[s for s in strs if ' ' in s][:25])
  else:print(u)
