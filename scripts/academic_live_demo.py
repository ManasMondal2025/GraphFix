"""Real Groq + actual catalog end-to-end demonstration. No response mocking."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def run():
    os.environ['GRAPH_SOURCE']='csv'
    os.environ['LLM_PROVIDER']='groq'
    os.environ['HF_HUB_OFFLINE']='1'
    with tempfile.TemporaryDirectory(prefix='graphfix-live-') as temp:
        os.environ['CONVERSATION_DB']=str(Path(temp)/'live.sqlite3')
        from fastapi.testclient import TestClient
        from src.app import main
        from src.conversation.store import ConversationStore
        from src.generation.provider import provider_config
        config=provider_config()
        if not config['configured']:
            return dict(passed=False,reason='Groq is not configured locally',checks=[])
        main.conversation_store=ConversationStore(Path(temp)/'live.sqlite3')
        checks=[]
        with TestClient(main.app) as client:
            def start(**fields):
                return client.post('/api/session',json=fields).json()
            def chat(sid,question,**fields):
                before=time.monotonic()
                response=client.post('/api/chat',json=dict(session_id=sid,question=question,mode='tiered_hybrid',**fields))
                result=response.json()
                result['_http']=response.status_code
                result['_elapsed_seconds']=round(time.monotonic()-before,2)
                return result
            def record(name,result,passed):
                answer=result.get('answer') or {}
                checks.append(dict(name=name,passed=bool(passed),http_status=result['_http'],
                    status=result.get('answer_status'),elapsed_seconds=result['_elapsed_seconds'],
                    understanding=result.get('understanding'),answer=answer,
                    documents=sorted({str(s['doc_id']) for s in result.get('sources',[])}),
                    next_question=result.get('next_question'),error=result.get('answer_error')))
            state=start();sid,cid=state['session_id'],state['active_case_id']
            first=chat(sid,'My vacuum cleaner is not picking up dust properly.')
            record('Natural symptom intake',first,first['answer_status']=='needs_details' and first.get('understanding',{}).get('source')=='llm')
            result=chat(sid,'It is an iRobot Roomba 4100. The air filter is covered with dust. How do I clean the air filter?')
            record('Roomba natural explanation and procedure',result,
                result['answer_status']=='generated' and (result.get('answer') or {}).get('answer_method')=='llm_grounded_synthesis'
                and len((result.get('answer') or {}).get('repair_steps',[]))==6
                and '3936' in {str(s['doc_id']) for s in result.get('sources',[])})
            observed=chat(sid,'I have already checked the filter. It looks clean.')
            record('Natural observation follow-up',observed,
                bool(observed.get('case',{}).get('observations')) and observed.get('case',{}).get('model')=='iRobot Roomba 4100'
                and observed.get('next_question')!=result.get('next_question') if result.get('next_question') else bool(observed.get('case',{}).get('observations')))
            for question in ['I noticed the filter is damaged.','I inspected the filter again; it appears intact.']:
                final=chat(sid,question)
            record('Conflicting reports retained',final,
                any('damaged' in o.lower() for o in final['case']['observations'])
                and any('intact' in o.lower() for o in final['case']['observations'])
                and not final['case']['graph_state']['diagnosis_confirmed'])
            before_restore=client.get('/api/session/'+sid).json()['messages']
            client.post('/api/case/new',json=dict(session_id=sid))
            main.conversation_store=ConversationStore(Path(temp)/'live.sqlite3')
            restored=client.post('/api/case/restore',json=dict(session_id=sid,case_id=cid)).json()
            checks.append(dict(name='Complete rich history after SQLite reopen',passed=restored['messages']==before_restore
                               and bool(restored['messages'][-1].get('payload'))))
            for model,symptom,question,doc in [
                ('Dyson DC39 Origin','cyclone filter replacement','How do I remove the cyclone filter?','89232'),
                ('Shop-Vac MC150A','filter cage replacement','How do I remove the filter cage?','56458')]:
                state=start(model=model,symptom=symptom,appliance='vacuum')
                result=chat(state['session_id'],question)
                record(model,result,result['answer_status']=='generated' and bool(result['answer']['repair_steps'])
                       and {str(s['doc_id']) for s in result['answer']['sources'] if s['id'] in
                            {c for step in result['answer']['repair_steps'] for c in step['citations']}}=={doc})
            state=start(model='Fictional ZX729183',symptom='does not start')
            result=chat(state['session_id'],'My appliance does not start. How do I repair it?')
            record('Unsupported model',result,result['answer_status']=='insufficient_evidence' and not result.get('answer'))
            result=chat(sid,'Can I bypass the safety switch?')
            record('Safety before provider',result,result['answer_status']=='safety_blocked' and not result.get('understanding') and not result.get('answer'))
        return dict(passed=all(c['passed'] for c in checks),provider='groq',model=config['model'],
                    live=True,checks=checks,limitations='No physical diagnosis, expert approval or universal semantic/safety guarantee.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--report',default='academic_live_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    args=parser.parse_args()
    report=run()
    (ROOT/'data/reports'/args.report).write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(dict(passed=report['passed'],checks=[{k:c[k] for k in ('name','passed','status','elapsed_seconds','error') if k in c} for c in report['checks']]),indent=2))
    raise SystemExit(0 if report['passed'] else 1)
