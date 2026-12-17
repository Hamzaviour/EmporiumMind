import asyncio, json, sys
sys.path.insert(0,'.')
from backend.orchestrator import Mission
ev=[]
def emit(e): ev.append(e)
async def main(v):
    m=Mission(emit,speed=1000)
    s=await m.run(v)
    for e in ev:
        t=e["type"]; d=e["data"]
        if t in("chat","event","phase","critique","adapt"): print(t, json.dumps(d,ensure_ascii=False)[:260])
        if t=="agent" and d["status"] in("adapting","remembering","repairing"): print("  AGENT",d["agent"],d["thought"][:200])
        if t=="plan": print("  PLAN",d["version"],d["technique"],d["total"],[p["item"] for p in d["plan"]])
    print("SUMMARY",json.dumps(s,ensure_ascii=False)[:1500]); ev.clear()
asyncio.run(main(int(sys.argv[1])))
