"""Generate a Postman collection from the actual API schema."""
import json
from backend.app.main import app
from backend.db.connection import ROOT

examples={
"/auth/register":{"name":"Demo","email":"demo@example.org","password":"change-this-demo-password"},
"/auth/login":{"email":"demo@example.org","password":"change-this-demo-password"},
"/auth/me":{"name":"Updated Demo"},
"/auth/change-password":{"old_password":"change-this-demo-password","new_password":"another-demo-password"},
"/applications":{"company_name":"Demo Company","job_role":"Engineer"},
"/applications/{id}":{"location":"Bangalore"},
"/applications/{id}/status":{"application_status":"Shortlisted"},
"/chat/sessions":{"title":"Demo chat"},
"/chat/sessions/{id}":{"title":"Renamed chat"},
"/chat/message":{"session_id":1,"message":"I applied to Google"},
"/chat/stream":{"session_id":1,"message":"Uska status kya hai?"},
"/chat/confirm":{"session_id":1},
"/chat/cancel":{"session_id":1},
"/rag/search":{"query":"Python FastAPI","mode":"hybrid"},
"/rag/ask":{"query":"Which jobs require Python?"},
"/reminders":{"application_id":1,"reminder_type":"Interview","reminder_date":"2030-01-01"},
"/reminders/{id}":{"description":"Prepare portfolio"}
}
def main():
    items=[]
    for path,operations in app.openapi()["paths"].items():
        short=path.removeprefix("/api/v1")
        for method,schema in operations.items():
            if method not in ("get","post","put","patch","delete"):continue
            routes=[path] if "{view}" not in path else [path.replace("{view}",name) for name in ("dashboard","summary","trends","status-distribution","location-distribution","role-distribution","conversion-rates")]
            for route in routes:
                headers=[]
                auth=not short.startswith("/auth/") or short in ("/auth/me","/auth/change-password")
                if path.startswith("/health"):auth=False
                if auth:headers.append({"key":"Authorization","value":"Bearer {{access_token}}"})
                if short in ("/auth/refresh","/auth/logout"):headers.append({"key":"X-CSRF-Token","value":"{{csrf_token}}"})
                if short in ("/chat/message","/chat/stream","/chat/confirm","/chat/cancel"):headers.append({"key":"Idempotency-Key","value":"{{$guid}}"})
                url="{{base_url}}"+route.replace("{id}","{{id}}")
                if method=="delete":url+="?confirmed=true"
                request={"method":method.upper(),"header":headers,"url":url}
                if method in ("post","put","patch") and short in examples:
                    request["body"]={"mode":"raw","raw":json.dumps(examples[short],indent=2),"options":{"raw":{"language":"json"}}}
                    headers.append({"key":"Content-Type","value":"application/json"})
                if short=="/applications/import":
                    request["body"]={"mode":"formdata","formdata":[{"key":"file","type":"file","src":""}]}
                item={"name":method.upper()+" "+route,"request":request}
                if short in ("/auth/login","/auth/refresh"):
                    item["event"]=[{"listen":"test","script":{"type":"text/javascript","exec":["if (pm.response.code === 200) { const t=pm.response.json(); pm.collectionVariables.set('access_token',t.access_token); pm.collectionVariables.set('csrf_token',t.csrf_token); }"]}}]
                items.append(item)
    result={"info":{"name":"ApplyMind AI Phase 10","schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},"variable":[{"key":"base_url","value":"http://127.0.0.1:8000"},{"key":"access_token","value":""},{"key":"csrf_token","value":""},{"key":"id","value":"1"}],"item":items}
    (ROOT/"examples/ApplyMind.postman_collection.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
if __name__=="__main__":main()
