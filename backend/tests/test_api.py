from fastapi.testclient import TestClient
from unittest.mock import patch
from backend.app.main import create_app
from backend.ai.base_provider import Reply
from backend.schemas import today_ist
from datetime import datetime, timedelta, timezone
import jwt

def test_auth_crud_chat(database):
    engine,_=database
    with TestClient(create_app(engine)) as client:
        base="/api/v1"
        signup={"name":"Test","email":"api@example.com","password":"local-password"}
        assert client.get(base+"/applications").status_code==401
        assert client.post(base+"/auth/register",json=signup).status_code==201
        assert client.post(base+"/auth/login",json={"email":signup["email"],"password":"bad"}).status_code==401
        token=client.post(base+"/auth/login",json={"email":signup["email"],"password":signup["password"]}).json()
        old_cookie=client.cookies.get("refresh_token")
        old_csrf=token["csrf_token"]
        headers={"Authorization":"Bearer "+token["access_token"]}
        claims=jwt.decode(token["access_token"],client.app.state.config.secret,algorithms=["HS256"],audience="applymind")
        claims["exp"]=datetime.now(timezone.utc)-timedelta(seconds=1)
        expired=jwt.encode(claims,client.app.state.config.secret,algorithm="HS256")
        assert client.get(base+"/auth/me",headers={"Authorization":"Bearer "+expired}).status_code==401
        assert client.get(base+"/auth/me",headers=headers).status_code==200
        assert client.patch(base+"/auth/me",headers=headers,json={"name":"Renamed"}).json()["name"]=="Renamed"
        assert client.post(base+"/auth/refresh").status_code==401
        token=client.post(base+"/auth/refresh",headers={"X-CSRF-Token":token["csrf_token"]}).json()
        assert client.post(base+"/auth/refresh",headers={"X-CSRF-Token":old_csrf,"Cookie":"refresh_token="+old_cookie}).status_code==401
        headers={"Authorization":"Bearer "+token["access_token"]}
        app=client.post(base+"/applications",headers=headers,json={"company_name":"Google","job_role":"Intern"}).json()
        ident=app["id"]
        assert client.patch(base+f"/applications/{ident}/status",headers=headers,json={"application_status":"Shortlisted"}).status_code==200
        assert len(client.get(base+f"/applications/{ident}/history",headers=headers).json())==2
        assert client.get(base+"/analytics/dashboard",headers=headers).json()["total_applications"]==1
        assert client.get(base+"/analytics/role-distribution",headers=headers).json()==[{"name":"Intern","value":1}]
        assert client.get(base+"/applications/export",headers=headers).status_code==200
        assert client.post(base+"/applications/import",headers=headers,files={"file":("test.csv",b"company_name,job_role\nAdobe,Intern\n","text/csv")}).status_code==200
        reminder=client.post(base+"/reminders",headers=headers,json={"application_id":ident,"reminder_type":"Interview","reminder_date":"2030-01-01"}).json()
        assert client.patch(base+f"/reminders/{reminder['id']}/complete",headers=headers).json()["completed"]
        session=client.post(base+"/chat/sessions",headers=headers,json={"title":"Demo"}).json()["id"]
        chat_headers={**headers,"Idempotency-Key":"request-one"}
        body={"session_id":session,"message":"I applied to Amazon"}
        with patch("backend.app.ai.local",return_value=None):
            first=client.post(base+"/chat/message",headers=chat_headers,json=body)
            assert first.status_code==200,first.text
            assert first.json()["success"]
            assert client.post(base+"/chat/message",headers=chat_headers,json=body).json()==first.json()
            follow=client.post(base+"/chat/stream",headers={**headers,"Idempotency-Key":"two"},json={"session_id":session,"message":"Uska status kya hai?"})
            assert "Amazon" in follow.text and "event: done" in follow.text
        assert len(client.get(base+"/chat/sessions/"+str(session),headers=headers).json()["messages"])==4
        assert client.post(base+"/auth/logout",headers={"X-CSRF-Token":token["csrf_token"]}).status_code==200
        assert client.get(base+"/auth/me",headers=headers).status_code==401


def test_one_sentence_application(database):
    engine,_=database
    with TestClient(create_app(engine)) as client:
        base="/api/v1"
        credentials={"email":"sentence@example.com","password":"local-password"}
        client.post(base+"/auth/register",json={"name":"Sentence Test",**credentials})
        token=client.post(base+"/auth/login",json=credentials).json()["access_token"]
        headers={"Authorization":"Bearer "+token}
        with patch("backend.app.resources.local",return_value=None):
            result=client.post(base+"/applications/from-text",headers=headers,json={"message":"Aaj maine Google mein AI Intern ke liye apply kiya hai, Pune location, ₹35k stipend, LinkedIn se."})
            assert result.status_code==201,result.text
            saved=result.json()
            assert saved["company_name"]=="Google"
            assert saved["job_role"]=="AI Intern"
            assert saved["location"]=="Pune"
            assert float(saved["stipend"])==35000
            assert saved["application_platform"]=="LinkedIn"
            assert client.post(base+"/applications/from-text",headers=headers,json={"message":"Delete Google"}).status_code==422
            assert client.post(base+"/applications/from-text",headers=headers,json={
                "message":"sabse pehle kis company me apply kiya tha"}).status_code==422
            assert client.post(base+"/applications/from-text",headers=headers,json={
                "message":"Google ka rejection aa gaya kya"}).status_code==422
            assert len(client.get(base+"/applications",headers=headers).json())==1


def test_weekly_application_lookup_from_sentence(database):
    engine,_=database
    with TestClient(create_app(engine)) as client:
        base="/api/v1"
        credentials={"email":"weekly@example.com","password":"local-password"}
        client.post(base+"/auth/register",json={"name":"Weekly Test",**credentials})
        headers={"Authorization":"Bearer "+client.post(base+"/auth/login",json=credentials).json()["access_token"]}
        other={"email":"other-weekly@example.com","password":"local-password"}
        client.post(base+"/auth/register",json={"name":"Other User",**other})
        other_headers={"Authorization":"Bearer "+client.post(base+"/auth/login",json=other).json()["access_token"]}
        today=today_ist()
        old=client.post(base+"/applications",headers=headers,json={
            "company_name":"Google","applied_date":str(today-timedelta(days=7))})
        assert old.status_code==201,old.text
        assert client.post(base+"/applications",headers=other_headers,json={
            "company_name":"Private Company","applied_date":str(today)}).status_code==201
        with patch("backend.app.resources.local",return_value=None):
            saved=client.post(base+"/applications/from-text",headers=headers,json={
                "message":"Maine Adjudo_AI me apply kiya hai - mail bheja hai usme role-> ML intern"})
        assert saved.status_code==201,saved.text
        assert saved.json()["job_role"]=="ML intern"
        assert saved.json()["company_name"]=="Adjudo_AI"
        session=client.post(base+"/chat/sessions",headers=headers,json={"title":"Weekly"}).json()["id"]
        def chat(message):
            response=client.post(base+"/chat/message",headers={**headers,"Idempotency-Key":message},
                                 json={"session_id":session,"message":message})
            assert response.status_code==200,response.text
            return response.json()
        with patch("backend.app.ai.local",return_value=None):
            for query in ("Where did I apply this week?", "When did I apply at Google?",
                          "Is hafte maine konsi company me apply kiya?", "Which companies did I apply to today?"):
                result=chat(query)
                assert result["success"],result
                if query.startswith("When"):
                    assert result["application_id"]==old.json()["id"]
                else:
                    assert [row["company_name"] for row in result["data"]]==["Adjudo_AI"],result
                    assert "Adjudo_AI" in result["message"]
            result=chat("Where did I apply last week?")
            assert [row["company_name"] for row in result["data"]]==["Google"]


def test_free_form_company_role_and_monthly_stipend(database):
    engine,_=database
    with TestClient(create_app(engine)) as client:
        base="/api/v1"
        credentials={"email":"free-form@example.com","password":"local-password"}
        client.post(base+"/auth/register",json={"name":"Free Form Test",**credentials})
        token=client.post(base+"/auth/login",json=credentials).json()["access_token"]
        headers={"Authorization":"Bearer "+token}
        message="CARS24 company me apply kiya data science role ke liye. Stipend - 40000 /mon\n\ncompany name : - > CARS24"
        with patch("backend.app.resources.local",return_value=None):
            result=client.post(base+"/applications/from-text",headers=headers,json={"message":message})
            assert result.status_code==201,result.text
            assert result.json()["company_name"]=="CARS24"
            assert result.json()["job_role"]=="data science"
            assert float(result.json()["stipend"])==40000
            row=client.get(base+"/applications/"+str(result.json()["id"]),headers=headers).json()
            assert row["job_role"]=="data science"
            assert float(row["stipend"])==40000
        session=client.post(base+"/chat/sessions",headers=headers,json={"title":"Role lookup"}).json()["id"]
        with patch("backend.app.ai.local",return_value=None):
            result=client.post(base+"/chat/message",headers={**headers,"Idempotency-Key":"lookup"},
                               json={"session_id":session,"message":"Where did I apply this week?"})
            assert result.json()["data"][0]["company_name"]=="CARS24"
            result=client.post(base+"/chat/message",headers={**headers,"Idempotency-Key":"role"},
                               json={"session_id":session,"message":"role kya hai?"})
            assert result.json()["data"]=={"job_role":"data science"}

def test_rag_and_isolation(database):
    engine,_=database
    with TestClient(create_app(engine)) as client:
        base="/api/v1"
        def account(name):
            body={"name":name,"email":name+"@example.org","password":"local-password"}
            assert client.post(base+"/auth/register",json=body).status_code==201
            login=client.post(base+"/auth/login",json={"email":body["email"],"password":body["password"]}).json()
            return {"Authorization":"Bearer "+login["access_token"]}
        first=account("first")
        second=account("second")
        app=client.post(base+"/applications",headers=first,json={"company_name":"Private","job_description":"Develop Python FastAPI backend services"}).json()
        assert client.get(base+f"/applications/{app['id']}",headers=second).status_code==404
        for mode in ("semantic","keyword","hybrid"):
            response=client.post(base+"/rag/search",headers=first,json={"query":"Python FastAPI","mode":mode})
            assert response.status_code==200,response.text
            assert response.json()["sources"][0]["company_name"]=="Private"
        assert client.post(base+"/rag/search",headers=second,json={"query":"Python FastAPI"}).json()["sources"]==[]
        with patch("backend.app.ai.local",return_value=None):
            assert client.post(base+"/rag/ask",headers=first,json={"query":"Python FastAPI"}).json()["sources"]
        from unittest.mock import Mock
        from backend.ai.config import Settings
        from backend.ai.llm_service import LLMService
        provider=Mock()
        provider.chat.return_value=Reply("Private develops Python services [1].",0.1,25,10)
        with patch("backend.app.ai.local",return_value=LLMService(provider,Settings())):
            result=client.post(base+"/rag/ask",headers=first,json={"query":"Python FastAPI"}).json()
            assert "[1]" in result["answer"] and result["sources"][0]["citation"]==1
