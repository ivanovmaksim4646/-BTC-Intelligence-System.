"""Only a fresh, complete file bundle may skip a redundant fallback run."""
import datetime as dt,json,os
from pathlib import Path
NAMES=("context","history","events","liquidations","completion")
def refresh_needed(trigger,docs,now):
    if trigger not in ("workflow_run","schedule"):return True
    for name in NAMES:
        d=docs.get(name,{})
        try:t=dt.datetime.fromisoformat(d["generated_at_utc"].replace("Z","+00:00"))
        except (KeyError,ValueError,TypeError,AttributeError):return True
        if d.get("classification")!="advisory_only" or t.tzinfo is None or not 0<=(now-t).total_seconds()<600:return True
    return False
def main():
    docs={}
    for name in NAMES:
        try:docs[name]=json.loads(Path("data/BTC-advisory-"+name+("-v2" if name=="completion" else "-v1")+".json").read_text())
        except (ValueError,OSError):pass
    needed=refresh_needed(os.getenv("TRIGGER"),docs,dt.datetime.now(dt.timezone.utc))
    print("advisory refresh needed:",needed)
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("refresh="+str(needed).lower()+"\n")
if __name__=="__main__":main()
