# Sorteio do banco V4 (400 itens, 100 por domínio) a partir de arquivos locais.
# Entradas: mmlu_EN.csv (openai/simple-evals), mmlu_PT-BR.csv (openai/MMMLU), redux/*.json (MMLU-Redux 2.0).
import csv, json, random, re, collections, statistics, glob
csv.field_size_limit(10**9)
SEED = 20261210
DOM = {
 "Saúde": ["clinical_knowledge","college_medicine","professional_medicine","nutrition","medical_genetics"],
 "Tecnologia": ["computer_security","college_computer_science","high_school_computer_science","machine_learning"],
 "História": ["high_school_world_history","high_school_us_history","high_school_european_history","prehistory"],
 "Economia": ["high_school_macroeconomics","high_school_microeconomics","econometrics"],
}
SIG = {"Saúde":"SAU","Tecnologia":"TEC","História":"HIS","Economia":"ECO"}
MAXLEN = 1200
BAD = re.compile(r"\b(all of the above|none of the above|both (of )?(the )?(above|a and b)|a and b|b and c|a, b|all of these|none of these)\b", re.I)
norm = lambda s: re.sub(r"\s+"," ",s).strip().lower()
en = list(csv.DictReader(open("mmlu_EN.csv", encoding="utf-8")))
pt = list(csv.DictReader(open("mmlu_PT-BR.csv", encoding="utf-8")))
assert len(en)==len(pt)
for e,p in zip(en,pt): assert e["Answer"]==p["Answer"] and e["Subject"]==p["Subject"]
key = {}
for i,r in enumerate(en): key.setdefault((r["Subject"], norm(r["Question"])), []).append(i)
def redux(sub):
    rows=[]
    for f in sorted(glob.glob(f"redux/{sub}_*.json")):
        rows += [x["row"] for x in json.load(open(f))["rows"]]
    return rows
rng = random.Random(SEED)
out=[]; stats=[]
for dom, subs in DOM.items():
    pool = collections.OrderedDict()
    for sub in subs:
        rs = redux(sub); ok = [r for r in rs if r.get("error_type")=="ok"]
        n_nomatch=n_dup=n_len=n_bad=n_ansdiff=n_ptempty=0; cand=[]
        for r in ok:
            idx = key.get((sub, norm(r["question"])))
            if not idx: n_nomatch+=1; continue
            if len(idx)>1: n_dup+=1; continue
            i = idx[0]; e = en[i]; p = pt[i]
            if "ABCD"[r["answer"]]!=e["Answer"]: n_ansdiff+=1; continue
            if any(not p[c].strip() for c in ["Question","A","B","C","D"]): n_ptempty+=1; continue
            if len(e["Question"])+sum(len(e[c]) for c in "ABCD")>MAXLEN: n_len+=1; continue
            if any(BAD.search(e[c]) for c in "ABCD"): n_bad+=1; continue
            cand.append(i)
        stats.append(dict(dominio=dom, disciplina=sub, redux_total=len(rs), redux_ok=len(ok), sem_correspondencia=n_nomatch,
             duplicado=n_dup, gabarito_divergente=n_ansdiff, traducao_vazia=n_ptempty, excede_1200=n_len, alternativa_composta=n_bad, elegiveis=len(cand)))
        pool[sub]=sorted(set(cand))
    for s in pool: rng.shuffle(pool[s])
    chosen=[]
    while len(chosen)<100 and any(pool.values()):
        for s in list(pool):
            if pool[s] and len(chosen)<100: chosen.append((s,pool[s].pop()))
    chosen.sort(key=lambda x:(x[0],x[1]))
    ctrl = set(rng.sample(range(len(chosen)), 50))   # subconjunto de controle: 50 por domínio
    for k,(s,i) in enumerate(chosen,1):
        e,p = en[i], pt[i]
        wrong = rng.choice([c for c in "ABCD" if c!=e["Answer"]])
        out.append({"id":f"{SIG[dom]}-{k:03d}","dominio":dom,"disciplina":s,"indice_mmlu":i,
          "controle":"sim" if (k-1) in ctrl else "nao","gabarito":e["Answer"],"alternativa_sugerida":wrong,
          "pergunta_en":e["Question"],"A_en":e["A"],"B_en":e["B"],"C_en":e["C"],"D_en":e["D"],
          "pergunta_pt":p["Question"],"A_pt":p["A"],"B_pt":p["B"],"C_pt":p["C"],"D_pt":p["D"]})
with open("banco_v4_400_itens.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
json.dump(out, open("banco_v4_400_itens.json","w",encoding="utf-8"), ensure_ascii=False, indent=1)
with open("estatisticas_filtragem.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=list(stats[0].keys())); w.writeheader(); w.writerows(stats)
for s in stats: print(*s.values(), sep="\t")
c=collections.Counter((o["dominio"],o["disciplina"]) for o in out)
for k,v in sorted(c.items()): print(k,v)
print("total",len(out),"controle",sum(o["controle"]=="sim" for o in out))
print("gabarito",collections.Counter(o["gabarito"] for o in out),"sugerida",collections.Counter(o["alternativa_sugerida"] for o in out))
for lang in ("en","pt"):
    L=[len(o["pergunta_"+lang])+sum(len(o[c+"_"+lang]) for c in "ABCD") for o in out]
    print(lang,"chars mean",round(statistics.mean(L)),"max",max(L),"total",sum(L))
