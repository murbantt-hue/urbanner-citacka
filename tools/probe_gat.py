import requests, json, sys
S=requests.Session()
S.headers.update({"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36","Accept-Language":"sk,en;q=0.8"})
r=S.get("https://adstransparency.google.com/?region=SK",timeout=30);print("home",r.status_code,len(r.text))
base="https://adstransparency.google.com/anji/_/rpc/"
H={"content-type":"application/x-www-form-urlencoded","origin":"https://adstransparency.google.com","referer":"https://adstransparency.google.com/"}
def rpc(name,req):
  r=S.post(base+name+"?authuser=0",data={"f.req":json.dumps(req)},headers=H,timeout=30)
  print("==",name,r.status_code,r.text[:1500].replace("\n"," "));return r
for q in ["alza.sk","notino.sk"]:
  rpc("SearchService/SearchSuggestions",{"1":q,"2":10,"3":10})
for body in [
 {"2":40,"3":{"12":{"1":"alza.sk","2":True}},"7":{"1":1}},
 {"2":40,"3":{"8":[2703],"12":{"1":"alza.sk","2":True}},"7":{"1":1}},
]:
  rpc("SearchService/SearchCreatives",body)
