"""Read-only paper experience learner. No trading, no live promotion.
Predict realized net R, not whether a setup obeys the course.
No price level or outcome-derived input. Only paper signal-time features.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import math
from pathlib import Path

MIN_TRAIN=50
MIN_VALID=20
RIDGE=4.0
STATES={"win","loss","be"}
FACTORS={"Структура M5","Структура M15","Структура H1","Структура H4",
         "Spot Delta M5","Spot Delta M15","Spot Delta H1","Spot Delta H4",
         "Futures Delta M5","Futures Delta M15","Futures Delta H1","Futures Delta H4",
         "OI","Funding","Mark/index","Order Book","BTC.D / TOTAL","Макро","ETF",
         "Карта ліквідацій","CVD","Сесія"}

def timestamp(x):
    if isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x):
        return float(x)
    if isinstance(x,str):
        try:
            d=dt.datetime.fromisoformat(x.replace("Z","+00:00"))
            return d.timestamp() if d.tzinfo else None
        except ValueError:pass
    return None

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def features(row,issued):
    f={"bias":1.}
    for key in ("direction","model","poi_kind","entry_mode","htf","fta_kind"):
        f[key+"="+str(row.get(key) or "missing")]=1.
    e,s,t=(row.get(k) for k in ("entry","stop_loss","take_profit"))
    if all(number(x) for x in (e,s,t)) and e>0 and s>0 and t>0:
        long=row.get("direction")=="long"
        risk=(e-s) if long else (s-e)
        reward=(t-e) if long else (e-t)
        if risk>0 and reward>0:
            f["gross_rr"]=min(reward/risk,10.)/10.
            f["risk_fraction"]=min(risk/e,.1)*10.
            fta=row.get("fta")
            if number(fta):
                f["fta_distance_r"]=max(-5.,min(5.,(fta-e)/risk if long else (e-fta)/risk))/5.
            else:f["fta_missing"]=1.
        else:f["geometry_missing"]=1.
    else:f["geometry_missing"]=1.
    c=row.get("signal_context")
    trusted=False
    if isinstance(c,dict):
        a,b=timestamp(c.get("asof_utc")),timestamp(c.get("context_asof_utc"))
        trusted=a is not None and b is not None and b<=a<=issued
    statuses={}
    if trusted:
        raw=c.get("factors")
        if not isinstance(raw,list):
            trusted=False
        else:
            for x in raw:
                if not isinstance(x,dict):
                    continue
                name,status=x.get("name"),x.get("status")
                if isinstance(name,str) and name in FACTORS and status in ("for","against","neutral","missing"):
                    if name in statuses and statuses[name]!=status:
                        trusted=False
                        break
                    statuses[name]=status
            # Timestamp-only/all-missing snapshots are not learning evidence.
            trusted=trusted and any(v!="missing" for v in statuses.values())
    if not trusted:
        statuses={}
    f["context_available" if trusted else "context_missing"]=1.
    for name in sorted(FACTORS):
        f["factor:"+name+"="+statuses.get(name,"missing")]=1.
    return f,trusted

def signal_geometry_audit(row, issued):
    """Read-only independent check of original signal geometry and chronology.
    Gross RR is not net RR. FTA before TP is context, not automatic rejection.
    Missing evidence stays unknown; no outcome or active/adjusted SL is used.
    """
    e,s,t=(row.get(k) for k in ("entry","stop_loss","take_profit"))
    direction=row.get("direction")
    issues=[];unknown=[]
    rr=None;fta_in_path=None
    if not all(number(v) and v>0 for v in (e,s,t)):
        unknown.append("original_geometry")
    else:
        risk=e-s if direction=="long" else s-e
        reward=t-e if direction=="long" else e-t
        if risk<=0 or reward<=0:
            issues.append("invalid_original_geometry")
        else:
            rr=reward/risk
            if rr<2:
                issues.append("gross_rr_below_2")
            fta=row.get("fta")
            if number(fta) and fta>0:
                fta_in_path=(e<fta<t if direction=="long" else t<fta<e)
            else:
                unknown.append("fta_price")
    for field in ("shift_close_utc","poi_available_at"):
        value=timestamp(row.get(field))
        if value is None:unknown.append(field)
        elif value>issued:issues.append(field+"_after_signal")
    return dict(gross_rr=rr,net_rr_verified=False,fta_before_tp=fta_in_path,
                issues=issues,unknown=unknown,
                status="issues_found" if issues else "incomplete" if unknown else "geometry_only",
                setup_validated=False)


def extract(rows):
    if not isinstance(rows,list):raise ValueError("expected paper journal array")
    unique={}; conflicts=set(); rejects=collections.Counter()
    for r in rows:
        if not isinstance(r,dict) or not r.get("id") or r.get("paper_only") is not True:
            rejects["not_verified_paper_row"]+=1;continue
        key=str(r["id"])
        if key in unique and unique[key]!=r:conflicts.add(key)
        unique[key]=r
    output=[]
    for key,r in unique.items():
        if key in conflicts:
            rejects["conflicting_duplicate_id"]+=1;continue
        issued=timestamp(r.get("issued_at_utc"))
        if issued is None or r.get("direction") not in ("long","short"):
            rejects["invalid_signal_time_or_direction"]+=1;continue
        f,context=features(r,issued)
        status=r.get("status") or "unknown"
        close=timestamp(r.get("closed_at")); label=r.get("r_multiple")
        realized=label if status in STATES and close is not None and close>issued and number(label) else None
        if status in STATES and realized is None:rejects["closed_label_unverified"]+=1
        output.append(dict(id=key,issued=issued,closed=close if realized is not None else None,
                           status=status,realized_r=realized,features=f,context_verified=context,
                           geometry_audit=signal_geometry_audit(r,issued),
                           model=r.get("model"),poi_kind=r.get("poi_kind"),direction=r.get("direction"),
                           cancel_reason=(r.get("cancel_reason") if status=="cancelled" and isinstance(r.get("cancel_reason"),str) and r["cancel_reason"].strip() else None)))
    return sorted(output,key=lambda r:(r["issued"],r["id"])),dict(rejects)

def mean(values):
    return sum(values)/len(values) if values else None

def fit(rows):
    """Fixed ridge regression via deterministic coordinate descent."""
    keys=sorted(set(k for r in rows for k in r["features"]))
    w={k:0. for k in keys}
    preds=[0.]*len(rows)
    columns={k:[(i,r["features"][k]) for i,r in enumerate(rows) if r["features"].get(k,0.)!=0.] for k in keys}
    for _ in range(80):
        for k,col in columns.items():
            old=w[k]; penalty=0. if k=="bias" else RIDGE
            new=sum(v*(rows[i]["realized_r"]-preds[i]+old*v) for i,v in col)/(sum(v*v for i,v in col)+penalty)
            w[k]=new
            for i,v in col:preds[i]+=(new-old)*v
    return w

def predict(w,f):
    return sum(w.get(k,0.)*v for k,v in f.items())

def walk_forward(labeled):
    # Fixed first 70% as development boundary. No future exits in training.
    # Final holdout predictions use only trades closed before each issuance.
    # Never choose thresholds or hyperparameters from holdout.
    n=len(labeled)
    split=max(MIN_TRAIN,int(.7*n))
    development=labeled[:split]
    holdout=labeled[split:]
    scores=[]
    for r in holdout:
        prior=[x for x in development if x["issued"]<r["issued"] and x["closed"]<r["issued"]]
        if len(prior)<MIN_TRAIN:continue
        base=mean([x["realized_r"] for x in prior])
        pred=predict(fit(prior),r["features"])
        scores.append(dict(id=r["id"],prediction=pred,baseline=base,actual=r["realized_r"],
                           training_count=len(prior),latest_training_close=max(x["closed"] for x in prior),
                           issued=r["issued"]))
    if len(scores)<MIN_VALID:
        return dict(status="insufficient_independent_samples",validation_count=len(scores),
                    min_train=MIN_TRAIN,min_validation=MIN_VALID,predictions=scores)
    model_mae=mean([abs(x["actual"]-x["prediction"]) for x in scores])
    base_mae=mean([abs(x["actual"]-x["baseline"]) for x in scores])
    return dict(status="research_evaluated_not_approved",validation_count=len(scores),
                model_mae=model_mae,baseline_mae=base_mae,predictions=scores,
                limitation="Outcome prediction only; no setup recognition or portfolio validation.")

def decision_audit(experience):
    """Retrospective observation only; never use cancellation reason as a feature.
    Target before entry is recorded policy outcome, not proof of a market trade.
    """
    unfilled=collections.Counter()
    pending=0
    for r in experience:
        status=r["status"]
        if status=="cancelled":
            unfilled["cancelled:"+(r.get("cancel_reason") or "unknown")]+=1
        elif status=="expired":
            unfilled["expired"]+=1
        elif status=="pending":
            pending+=1
    return dict(unfilled_total=sum(unfilled.values()),unfilled_reasons=dict(sorted(unfilled.items())),
                pending=pending,recorded_target_before_entry=unfilled["cancelled:target_before_entry"],
                missed_unissued_candidates=None,market_counterfactual_r=None,
                status="descriptive_not_counterfactual",
                limitations=["Unissued candidates are absent from this journal.",
                             "An unfilled target is not an executed trade or a strategy error."])


def report(rows):
    experience,rejects=extract(rows)
    labeled=[x for x in experience if x["realized_r"] is not None]
    counts=collections.Counter(x["status"] for x in experience)
    groups=[]
    for field in ("model","poi_kind","direction"):
        keys=sorted(set(str(x.get(field) or "missing") for x in labeled))
        for key in keys:
            v=[x["realized_r"] for x in labeled if str(x.get(field) or "missing")==key]
            groups.append(dict(factor=field,value=key,n=len(v),mean_net_r=mean(v),
                               status="descriptive_only" if len(v)<20 else "exploratory_not_validated"))
    # Legacy outcomes remain useful descriptive evidence, not context-model training.
    context_labeled=[x for x in labeled if x["context_verified"]]
    evaluation=walk_forward(context_labeled)
    evaluation["cohort"]="timestamp_verified_signal_context"
    evaluation["eligible_labeled_count"]=len(context_labeled)
    evaluation["excluded_missing_context"]=len(labeled)-len(context_labeled)
    return dict(schema=1,paper_only=True,promotion_allowed=False,source_rows=len(rows),
                unique_experience=len(experience),status_counts=dict(counts),rejections=rejects,
                decision_audit=decision_audit(experience),
                geometry_audit=dict(signal_count=len(experience),
                    statuses=dict(collections.Counter(x["geometry_audit"]["status"] for x in experience)),
                    issues=dict(collections.Counter(i for x in experience for i in x["geometry_audit"]["issues"])),
                    unknown=dict(collections.Counter(i for x in experience for i in x["geometry_audit"]["unknown"])),
                    fta_before_tp_count=sum(x["geometry_audit"]["fta_before_tp"] is True for x in experience),
                    status="research_only_not_setup_validation"),
                labeled_outcomes=len(labeled),context_verified=sum(x["context_verified"] for x in experience),
                labeled_context_verified=len(context_labeled),
                context_training_eligible=len(context_labeled),
                context_training_excluded=len(labeled)-len(context_labeled),
                net_r_total=sum(x["realized_r"] for x in labeled),groups=groups,
                model_evaluation=evaluation,
                missing_learning_inputs=["off-plan recognition labels","unissued/missed candidate events",
                                         "independent course annotations","complete signal-time context"],
                experience=experience)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--journal",required=True);p.add_argument("--output",required=True)
    args=p.parse_args()
    raw=Path(args.journal).read_bytes()
    result=report(json.loads(raw))
    result["journal_sha256"]=hashlib.sha256(raw).hexdigest()
    result["generated_at_utc"]=dt.datetime.now(dt.timezone.utc).isoformat()
    dest=Path(args.output);dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    print("AI_LEARNING_SUMMARY",json.dumps({k:v for k,v in result.items() if k not in ("experience","groups","model_evaluation")},ensure_ascii=False))
    print("AI_MODEL_EVALUATION",json.dumps({k:v for k,v in result["model_evaluation"].items() if k!="predictions"}))

if __name__=="__main__":main()
