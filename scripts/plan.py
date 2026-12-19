#!/usr/bin/env python3
"""PPI shared-stock integer optimizer. No inventory writes."""
import argparse
import itertools
import json
import math
import time
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

EPS = 1e-6
PALLETS_PER_TON = 40
MARKET_TON_KG = {"local": 900, "export": 1000}
MARKET_LABELS = {"local": "محلي", "export": "تصدير"}
MARKET_ALIASES = {"محلي": "local", "محلى": "local", "تصدير": "export",
                  "إنتاج محلي": "local", "انتاج محلي": "local"}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def number(value, name, minimum=0, integer=False):
    require(not isinstance(value, bool), f"{name}: expected number")
    try:
        v = float(value)
    except (ValueError, TypeError):
        raise ValueError(f"{name}: expected number")
    require(math.isfinite(v) and v >= minimum and (not integer or v.is_integer()), f"{name}: invalid value")
    return int(v) if integer else v

def D(v):
    return Decimal(str(v))

class Model:
    def __init__(self):
        self.lb, self.ub, self.integrality, self.rows, self.lows, self.highs = [], [], [], [], [], []
    def var(self, upper=np.inf, integer=False):
        idx = len(self.lb)
        self.lb.append(0); self.ub.append(upper); self.integrality.append(int(integer))
        return idx
    def row(self, expr, lo=-np.inf, hi=np.inf):
        self.rows.append(dict(expr)); self.lows.append(lo); self.highs.append(hi)
    def eq(self, expr, rhs=0):
        self.row(expr, rhs, rhs)
    def solve(self, objectives, time_limit):
        start = time.monotonic()
        incumbent = None
        status = []
        for name, expr in objectives:
            if not expr:
                continue
            remaining = time_limit - (time.monotonic() - start)
            if remaining <= 0 and incumbent is not None:
                status.append({"stage":name,"status":"not_run"})
                break
            c = np.zeros(len(self.lb))
            for k,v in expr.items():
                c[k] = v
            ri, ci, vals = [], [], []
            for i,row in enumerate(self.rows):
                for j,v in row.items():
                    ri.append(i); ci.append(j); vals.append(v)
            a = coo_matrix((vals,(ri,ci)), shape=(len(self.rows),len(c))).tocsc()
            result = milp(c, integrality=np.array(self.integrality), bounds=Bounds(self.lb,self.ub),
                          constraints=LinearConstraint(a,self.lows,self.highs),
                          options={"time_limit":max(0.01,remaining),"mip_rel_gap":0.0})
            status.append({"stage":name,"status":int(result.status),"message":str(result.message)})
            if result.x is None:
                if incumbent is None:
                    raise RuntimeError("No solver incumbent: "+str(result.message))
                break
            incumbent = np.asarray(result.x)
            if result.status != 0:
                break
            # Preserve the preceding objective up to numerical tolerance only.
            optimum = float(c@incumbent)
            self.row(expr, hi=optimum+max(1e-8,abs(optimum)*1e-9))
        require(incumbent is not None,"No solution")
        return incumbent, status, len(status)==sum(bool(e) for _,e in objectives) and all(s["status"]==0 for s in status)

def optimize(data):
    rules = data["rules"]
    orders_in = data["orders"]
    rolls_in = data["rolls"]
    require(orders_in and isinstance(orders_in,list),"Provide orders")
    require(isinstance(rolls_in,list),"Provide rolls as a list")
    basis = rules["quantity_basis"]
    gb = rules["gsm_basis"]
    require(basis in ("nominal","actual"),"Invalid quantity_basis")
    require(gb in ("commercial","grade"),"Invalid gsm_basis")
    below = number(rules["tolerance_below_pct"],"tolerance_below_pct")
    above = number(rules["tolerance_above_pct"],"tolerance_above_pct")
    require(below<100,"Below tolerance must be <100%")
    layer_counts = sorted(set(number(x,"layers",1,True) for x in rules["layers"]))
    require(layer_counts,"Provide layers")
    glue = {n:number(rules["glue_gsm_by_layers"][str(n)],"glue GSM") for n in layer_counts}
    require(glue.get(1,0)==0,"One paper layer has no adhesive interface")
    rotation = rules["rotation_allowed"]
    require(isinstance(rotation,bool),"rotation_allowed must be boolean")
    edge = number(rules["edge_trim_cm"],"edge_trim_cm")
    kerf = number(rules["kerf_cm"],"kerf_cm")
    glue_mult = number(rules.get("glue_applied_multiplier",1),"glue_applied_multiplier",1)
    glue_stock = rules.get("glue_stock_kg")
    if glue_stock is not None:
        glue_stock = number(glue_stock,"glue_stock_kg")
    max_width = number(rules.get("max_roll_width_cm",100000),"max_roll_width_cm",0.000001)
    min_width = number(rules.get("min_roll_width_cm",0),"min_roll_width_cm")
    require(min_width<=max_width,"Invalid width bounds")
    max_lanes = number(rules.get("max_lanes",100000),"max_lanes",1,True)
    cap = number(rules.get("max_candidates",15000),"max_candidates",1,True)
    time_limit = number(rules.get("time_limit_seconds",60),"time_limit_seconds",0.01)
    rolls = {}
    groups = defaultdict(list)
    warnings = ["هالك نظري للقص العرضي؛ لا يشمل فاقد بدء التشغيل أو الوصلات غير المحدد."]
    for r in rolls_in:
        rid = str(r["id"]).strip()
        require(rid and rid not in rolls,"Duplicate/blank roll ID")
        typ = str(r["type"]).strip()
        require(typ,"Paper type required")
        gsm = number(r["gsm"],"roll gsm",0.000001)
        width = number(r["width_cm"],"roll width",0.000001)
        kg = number(r["kg"],"roll kg")
        aggregate = r.get("aggregate",False)
        require(isinstance(aggregate,bool),"aggregate must be boolean")
        cost = r.get("cost_per_ton")
        if cost is not None: cost=number(cost,"cost")
        key = (width,typ,gsm)
        rolls[rid] = {"id":rid,"type":typ,"gsm":gsm,"width_cm":width,"kg":kg,"aggregate":aggregate,"cost_per_ton":cost,"group":key}
        groups[key].append(rid)
    for k, ids in groups.items():
        require(len({rolls[i]["aggregate"] for i in ids})==1,f"Mixed group/roll stock for {k}")
    gstock = {k:sum(rolls[r]["kg"] for r in ids) for k,ids in groups.items()}
    if any(r["aggregate"] for r in rolls.values()):
        warnings.append("بعض الأرصدة مجمعة؛ لا يمكن تأكيد عدد البكر المتزامنة أو الباقي لكل بكرة منها.")
    if glue_stock is None: warnings.append("رصيد اللصق غير مدخل؛ الاحتياج محسوب وغير مؤكد من المخزون.")
    if "glue_applied_multiplier" not in rules: warnings.append("تم افتراض أن وزن اللصق المستخدم يساوي وزنه المحتفظ به؛ يؤكد قبل التشغيل.")
    warnings.append("توزيع اللصق بالتساوي افتراضي، وتفترض الخطة إمكانية تبديل البكر والوصلات حسب الأطوال المحسوبة.")
    model = Model()
    orders = {}
    candidates = []
    widths = sorted({k[0] for k in groups if min_width <= k[0] <= max_width and gstock[k]>EPS})
    by_width = {w:sorted(k for k in groups if k[0]==w and gstock[k]>EPS) for w in widths}
    for o in orders_in:
        oid = str(o["id"]).strip()
        require(oid and oid not in orders,"Duplicate/blank order ID")
        market_raw = str(o.get("market", "")).strip().lower()
        market = MARKET_ALIASES.get(market_raw, market_raw)
        require(market in MARKET_TON_KG,
                f"{oid}: specify market as local (محلي) or export (تصدير)")
        ton_kg = MARKET_TON_KG[market]
        nominal_pallet_kg = D(ton_kg)/PALLETS_PER_TON
        nominal_pallet_g = nominal_pallet_kg*1000
        w = number(o["width_cm"],"order width",0.000001)
        l = number(o["length_cm"],"order length",0.000001)
        grade = number(o["grade"],"grade",1,True)
        a = float(D(w)*D(l)/10000)
        n = int(D(grade)*7000/(D(w)*D(l)))
        require(n>0,f"{oid}: sheets per pallet is zero")
        commercial = int(nominal_pallet_g*10000/(D(n)*D(w)*D(l)))
        grade_gsm_exact = nominal_pallet_g/(D(grade)*D("0.7"))
        grade_gsm = float(grade_gsm_exact)
        target = commercial if gb=="commercial" else int(grade_gsm_exact)
        ob = number(o.get("tolerance_below_pct",below),"order below tolerance")
        oa = number(o.get("tolerance_above_pct",above),"order above tolerance")
        require(ob<100,"Below tolerance must be <100%")
        require(("tons" in o) != ("pallets" in o),f"{oid}: supply tons or pallets, not both")
        if "pallets" in o:
            qty = number(o["pallets"],"pallets",1,True); unit = "pallets"
        else:
            tons = number(o["tons"],"tons",0.000001)
            if basis=="nominal":
                qty=number(D(tons)*PALLETS_PER_TON,"nominal pallets",1,True); unit="pallets"
            else:
                qty=float(D(tons)*ton_kg); unit="kg"
        requested_nominal_kg = float(D(qty)*nominal_pallet_kg) if unit=="pallets" else qty
        requested_market_tons = qty/PALLETS_PER_TON if unit=="pallets" else qty/ton_kg
        priority=number(o.get("priority",1),"priority",0,True)
        allowed=o.get("allowed_types")
        first=o.get("first_types")
        last=o.get("last_types")
        oc=set(o.get("layer_counts",layer_counts)) & set(layer_counts)
        ro=o.get("rotation_allowed",rotation)
        require(isinstance(ro,bool),"order rotation_allowed boolean")
        orientations=[(w,l)]+([(l,w)] if rotation and ro and w!=l else [])
        order={"id":oid,"dimensions_cm":[w,l],"grade":grade,"area_m2":a,
               "market":market,"market_label":MARKET_LABELS[market],
               "market_ton_kg":ton_kg,"nominal_pallet_kg":float(nominal_pallet_kg),
               "pallets_per_ton":PALLETS_PER_TON,"requested_reference_kg":requested_nominal_kg,
               "requested_market_tons":requested_market_tons,
               "sheets_per_pallet":n,"commercial_sheet_target_g":float(nominal_pallet_g/D(n)),
               "commercial_gsm":commercial,"underlying_grade_gsm":grade_gsm,
               "target_gsm":target,"target_gsm_min":target*(1-ob/100),"target_gsm_max":target*(1+oa/100),
               "priority":priority,"requested":qty,"quantity_unit":unit,"candidates":[]}
        orders[oid]=order
        def valid_recipe(seq):
            return (len(seq) in oc and all(allowed is None or k[1] in allowed for k in seq)
                    and (first is None or seq[0][1] in first)
                    and (last is None or seq[-1][1] in last))
        for rw in widths:
            keys=[k for k in by_width[rw] if allowed is None or k[1] in allowed]
            if not keys: continue
            cuts=[]
            for cross,along in orientations:
                lanes=min(max_lanes, int((D(rw)-D(edge)+D(kerf))/(D(cross)+D(kerf))))
                if lanes>0 and D(lanes)*D(cross)+D(lanes-1)*D(kerf)+D(edge)<=D(rw):
                    cuts.append((cross,along,lanes))
            if not cuts: continue
            recipes=set()
            if "recipes" in o:
                for recipe in o["recipes"]:
                    seq=tuple((rw,str(x["type"]),number(x["gsm"],"recipe GSM",0.000001)) for x in recipe)
                    if seq and all(k in keys for k in seq) and valid_recipe(seq): recipes.add(seq)
            else:
                for count in sorted(oc):
                    for combo in itertools.combinations_with_replacement(keys,count):
                        # Canonical middle order; choose compatible endpoints.
                        if count==1:
                            if valid_recipe(combo): recipes.add(combo)
                        else:
                            for f in sorted(set(combo)):
                                if first is not None and f[1] not in first: continue
                                rest=list(combo); rest.remove(f)
                                for e in sorted(set(rest)):
                                    if last is not None and e[1] not in last: continue
                                    mid=rest.copy(); mid.remove(e)
                                    seq=(f,*mid,e)
                                    if valid_recipe(seq): recipes.add(seq); break
                                else: continue
                                break
                        require(len(recipes)<=cap,"Too many recipes; narrow layer counts or specify recipe choices")
            for seq in sorted(recipes):
                total_glue=glue[len(seq)]
                gsm=sum(k[2] for k in seq)+total_glue
                if not order["target_gsm_min"]-EPS<=gsm<=order["target_gsm_max"]+EPS: continue
                counts=Counter(seq)
                # Physical rolls must be able to feed each simultaneous position.
                if any(not rolls[groups[k][0]]["aggregate"] and len([i for i in groups[k] if rolls[i]["kg"]>EPS])<v for k,v in counts.items()): continue
                pallet_kg=n*a*gsm/1000
                maxp=int(qty) if unit=="pallets" else math.ceil(qty/pallet_kg)+1
                for cross,along,lanes in cuts:
                    require(len(candidates)<cap,"Too many candidates; reduce recipe options or split input planning horizons")
                    p=model.var(maxp,True)
                    y=model.var(math.ceil(maxp*n/lanes),True)
                    active=model.var(1,True)
                    model.row({y:lanes,p:-n},0,lanes-1)
                    model.row({p:1,active:-maxp},hi=0)
                    model.row({p:1,active:-1},lo=0)
                    gross=rw*along/10000
                    good=cross*along*lanes/10000
                    c={"order":oid,"width":rw,"cross":cross,"along":along,"lanes":lanes,"seq":seq,"gsm":gsm,
                       "glue":total_glue,"pallet_kg":pallet_kg,"gross_cut":gross,"good_cut":good,
                       "p":p,"y":y,"active":active,"z":{}}
                    for k,multiplicity in counts.items():
                        unitkg=gross*k[2]/1000
                        eq={y:-multiplicity*unitkg}
                        for rid in groups[k]:
                            if rolls[rid]["kg"]<=EPS: continue
                            z=model.var(rolls[rid]["kg"])
                            c["z"][rid]=z; eq[z]=1
                            if not rolls[rid]["aggregate"]: model.row({z:1,y:-unitkg},hi=0)
                        model.eq(eq)
                    order["candidates"].append(len(candidates)); candidates.append(c)
    # Global stock and global glue constraints.
    all_usage=defaultdict(dict)
    for c in candidates:
        for rid,z in c["z"].items(): all_usage[rid][z]=1
    for rid, e in all_usage.items(): model.row(e,hi=rolls[rid]["kg"])
    glue_expr={c["y"]:c["gross_cut"]*c["glue"]*glue_mult/1000 for c in candidates if c["glue"]}
    if glue_stock is not None and glue_expr: model.row(glue_expr,hi=glue_stock)
    unmet=defaultdict(dict); over={}; dev={}; waste={}; scarcity={}; cost={}; active={}
    all_cost=bool(rolls) and all(r["cost_per_ton"] is not None for r in rolls.values())
    for oid,o in orders.items():
        cs=[candidates[i] for i in o["candidates"]]
        u=model.var(o["requested"]); o["unmet_var"]=u
        e={c["p"]:1 if o["quantity_unit"]=="pallets" else c["pallet_kg"] for c in cs}
        e[u]=1
        if o["quantity_unit"]=="kg":
            v=model.var(max((c["pallet_kg"] for c in cs),default=0)); e[v]=-1
            over[v]=1
        model.eq(e,o["requested"])
        unmet[o["priority"]][u]=1/o["requested"]
    for c in candidates:
        o=orders[c["order"]]
        dev[c["p"]]=abs(c["gsm"]-o["target_gsm"])*o["sheets_per_pallet"]*o["area_m2"]/1000
        waste[c["y"]]=(c["gross_cut"]-c["good_cut"])*c["gsm"]/1000
        active[c["active"]]=1
        for rid,z in c["z"].items():
            scarcity[z]=1/gstock[rolls[rid]["group"]]
            if all_cost: cost[z]=rolls[rid]["cost_per_ton"]/1000
    objectives=[(f"shortage_priority_{p}",unmet[p]) for p in sorted(unmet,reverse=True)]
    objectives += [("overdelivery_kg",over),("gsm_deviation",dev),("trim_kg",waste),("stock_pressure",scarcity),("cost",cost),("batches",active)]
    # Drop zero-only stages.
    objectives=[(n,{i:v for i,v in e.items() if abs(v)>1e-12}) for n,e in objectives]
    sol, stages, optimal=model.solve(objectives,time_limit)
    batches=[]; ledger=[]; balances={rid:r["kg"] for rid,r in rolls.items()}; delivered=defaultdict(float)
    delivered_kg=defaultdict(float); delivered_pallets=defaultdict(int)
    def use(rid, kg, layer, bid, c, run_start=None, run_end=None):
        if kg<=1e-8: return
        before=balances[rid]; after=before-kg
        require(after>=-1e-4,f"Roll capacity violated {rid}")
        after=max(0,after); balances[rid]=after
        trim=kg*(1-c["good_cut"]/c["gross_cut"])
        ledger.append({"batch":bid,"roll_id":rid,"aggregate":rolls[rid]["aggregate"],"layer":layer,
                       "before_kg":before,"used_kg":kg,"trim_kg":trim,"remaining_kg":after,
                       "run_start_m":run_start,"run_end_m":run_end})
    for c in candidates:
        p=round(sol[c["p"]]); y=round(sol[c["y"]])
        if not p: require(y==0,"Cuts without pallets"); continue
        o=orders[c["order"]]; bid=f"B{len(batches)+1:03}"
        require(p*o["sheets_per_pallet"]<=y*c["lanes"]<p*o["sheets_per_pallet"]+c["lanes"],"Cut count mismatch")
        gross=c["gross_cut"]*y; good=c["good_cut"]*y; run=y*c["along"]/100
        layer_detail=[{"position":i+1,"type":k[1],"gsm":k[2],"width_cm":k[0],"required_kg":gross*k[2]/1000} for i,k in enumerate(c["seq"])]
        for k,m in Counter(c["seq"]).items():
            positions=[i+1 for i,x in enumerate(c["seq"]) if x==k]
            layerkg=gross*k[2]/1000
            allocations=[(rid,max(0,float(sol[z]))) for rid,z in c["z"].items() if rolls[rid]["group"]==k]
            require(abs(sum(v for _,v in allocations)-m*layerkg)<1e-3,"Layer allocation mismatch")
            # McNaughton wrap-around feed schedule: a physical roll has at most one
            # layer worth of length; any wrap uses disjoint time intervals.
            pos=0; offset=0.
            for rid,v in allocations:
                if not rolls[rid]["aggregate"]: require(v<=layerkg+1e-4,"Simultaneous roll violation")
                while v>1e-7 and pos<m:
                    take=min(v,layerkg-offset)
                    start=offset/layerkg*run; end=(offset+take)/layerkg*run
                    use(rid,take,positions[pos],bid,c,start,end)
                    v-=take; offset+=take
                    if layerkg-offset<1e-6: pos+=1; offset=0.
                require(v<1e-4,"Excess allocation")
        batch_ledger=[row for row in ledger if row["batch"]==bid]
        paper_used=sum(row["used_kg"] for row in batch_ledger)
        paper_trim=sum(row["trim_kg"] for row in batch_ledger)
        applied_glue=gross*c["glue"]*glue_mult/1000
        retained_glue=gross*c["glue"]/1000
        glue_trim=(gross-good)*c["glue"]/1000
        finished=p*c["pallet_kg"]
        extra=y*c["lanes"]-p*o["sheets_per_pallet"]
        extra_kg=extra*o["area_m2"]*c["gsm"]/1000
        require(abs(paper_used+applied_glue-paper_trim-glue_trim-(applied_glue-retained_glue)-finished-extra_kg)<1e-3,"Batch mass balance failure")
        batches.append({"id":bid,"order":c["order"],"market":o["market"],"market_label":o["market_label"],
                        "market_ton_kg":o["market_ton_kg"],"nominal_pallet_kg":o["nominal_pallet_kg"],
                        "roll_width_cm":c["width"],"cross_cm":c["cross"],
                        "machine_direction_cm":c["along"],"lanes":c["lanes"],"cuts":y,"run_m":run,
                        "pallets":p,"sheets_per_pallet":o["sheets_per_pallet"],"extra_sheets":extra,"extra_kg":extra_kg,
                        "target_gsm":o["target_gsm"],"actual_gsm":c["gsm"],"gsm_difference":c["gsm"]-o["target_gsm"],
                        "sheet_g":c["gsm"]*o["area_m2"],"pallet_kg":c["pallet_kg"],"delivered_kg":finished,
                        "nominal_market_tons":p/PALLETS_PER_TON,"delivered_market_tons":finished/o["market_ton_kg"],
                        "paper_layers":layer_detail,"glue_total_gsm":c["glue"],
                        "glue_per_interface_gsm":c["glue"]/(len(c["seq"])-1) if len(c["seq"])>1 else 0,
                        "paper_used_kg":paper_used,"paper_trim_kg":paper_trim,"glue_used_kg":applied_glue,
                        "glue_trim_kg":glue_trim,"nonretained_glue_kg":applied_glue-retained_glue,
                        "total_trim_kg":paper_trim+glue_trim,"trim_pct":100*(1-good/gross)})
        delivered[c["order"]]+=p if o["quantity_unit"]=="pallets" else finished
        delivered_kg[c["order"]]+=finished
        delivered_pallets[c["order"]]+=p
    for oid,o in orders.items():
        o["planned_pallets"]=delivered_pallets[oid]
        o["delivered_kg"]=delivered_kg[oid]
        o["nominal_market_tons"]=delivered_pallets[oid]/PALLETS_PER_TON
        o["delivered_market_tons"]=delivered_kg[oid]/o["market_ton_kg"]
        o["planned"]=delivered[oid]; o["shortage"]=max(0,o["requested"]-o["planned"])
        o["overdelivery"]=max(0,o["planned"]-o["requested"])
        o["candidate_count"]=len(o.pop("candidates")); o.pop("unmet_var")
        o["status"]="complete" if o["shortage"]<1e-5 else "partial" if o["planned"]>EPS else "unplanned"
    # Ensure independent roll-feed intervals do not overlap.
    feed=defaultdict(list)
    for row in ledger:
        if not row["aggregate"]: feed[row["batch"],row["roll_id"]].append((row["run_start_m"],row["run_end_m"]))
    for intervals in feed.values():
        intervals.sort()
        require(all(a[1]<=b[0]+1e-5 for a,b in zip(intervals,intervals[1:])),"Roll feeds overlap")
    # Show each roll's before/after in actual run order, even where allocation
    # wrapped from the end of one paper position to the start of another.
    ledger.sort(key=lambda x:(x["batch"],x["roll_id"],x["run_start_m"] or 0,x["layer"]))
    balances={rid:r["kg"] for rid,r in rolls.items()}
    for row in ledger:
        rid=row["roll_id"]
        row["before_kg"]=balances[rid]
        remaining=balances[rid]-row["used_kg"]
        require(remaining>=-1e-4,"Chronological roll balance violated")
        row["remaining_kg"]=max(0,remaining)
        balances[rid]=row["remaining_kg"]
    stock=[]
    for rid,r in rolls.items():
        stock.append({k:v for k,v in r.items() if k!="group"} | {"used_kg":r["kg"]-balances[rid],
                     "trim_kg":sum(x["trim_kg"] for x in ledger if x["roll_id"]==rid),"remaining_kg":balances[rid]})
    glue_used=sum(b["glue_used_kg"] for b in batches)
    if glue_stock is not None: require(glue_used<=glue_stock+1e-4,"Glue stock exceeded")
    totals={k:sum(b[k] for b in batches) for k in ("pallets","delivered_kg","extra_sheets","extra_kg","paper_used_kg","paper_trim_kg","glue_used_kg","glue_trim_kg","nonretained_glue_kg","total_trim_kg")}
    totals["glue_remaining_kg"]=None if glue_stock is None else max(0,glue_stock-glue_used)
    totals["paper_remaining_kg"]=sum(balances.values())
    # Never sum local and export commercial tons as though their physical mass matched.
    totals["by_market"]={}
    for market, ton_kg in MARKET_TON_KG.items():
        market_orders=[o for o in orders.values() if o["market"]==market]
        if not market_orders:
            continue
        market_batches=[b for b in batches if b["market"]==market]
        totals["by_market"][market]={
            "market_label":MARKET_LABELS[market],"market_ton_kg":ton_kg,
            "nominal_pallet_kg":ton_kg/PALLETS_PER_TON,
            "requested_market_tons":sum(o["requested_market_tons"] for o in market_orders),
            "requested_reference_kg":sum(o["requested_reference_kg"] for o in market_orders),
            "pallets":sum(b["pallets"] for b in market_batches),
            "nominal_market_tons":sum(b["nominal_market_tons"] for b in market_batches),
            "delivered_market_tons":sum(b["delivered_market_tons"] for b in market_batches),
            "delivered_kg":sum(b["delivered_kg"] for b in market_batches),
            "total_trim_kg":sum(b["total_trim_kg"] for b in market_batches)}
    return {"status":"proposed","proven_optimal_for_model":optimal,"solver_stages":stages,
            "rules":rules,"warnings":warnings,"orders":list(orders.values()),"batches":batches,
            "roll_ledger":ledger,"stock":stock,"totals":totals}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path); parser.add_argument("-o","--output",type=Path)
    args=parser.parse_args()
    try:
        data=json.loads(args.input.read_text(encoding="utf-8"))
        plan=optimize(data)
        output=json.dumps(plan,ensure_ascii=False,indent=2,allow_nan=False)
        if args.output: args.output.write_text(output+"\n",encoding="utf-8")
        else: print(output)
    except (ValueError,KeyError,TypeError,RuntimeError) as ex:
        parser.exit(2, f"Planning error: {ex}\n")

if __name__=="__main__":
    main()
