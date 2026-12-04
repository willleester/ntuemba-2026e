# 比賽日（12/6）由 GitHub Actions 每 5 分鐘執行：讀大會（focusline）公開成績 API，
# 只留下台大的隊伍／隊員，寫到 data/score.json 給網站的「即時成績」區塊讀。
# 不需要任何金鑰；只用 Python 標準函式庫。
#
# 大會 API 的格式（2026/12/4 用過去的接力賽確認）：
# - 一定要帶組別代碼 categoryName=100101…100107（A–G 組），不帶會漏組別；每頁約 30 筆，page 從 1 開始。
# - 接力隊的一筆：name = 全隊隊員姓名用「、」串起來（沒有隊名），gunTime = 全隊成績，totalSort = 名次。
# - 有些比賽每一棒另外一筆：name = 單一姓名，number 像「TD06-1」（隊號-棒次）。
# 所以用「隊員姓名」比對是不是台大，不靠隊名。
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

CODE = "61206LO"
API = "https://score.focusline.com.tw/api/Member/focusline"
CATS = [f"1001{i:02d}" for i in range(1, 8)]  # A–G 組
OUT = "data/score.json"
TAIPEI = timezone(timedelta(hours=8))
SCHOOL = ["台大", "臺大", "台灣大學", "臺灣大學"]
FIELDS = ("name", "number", "gender", "category", "group", "gunTime", "totalSort", "modifidy")


HTML = open("index.html", encoding="utf-8").read()


def our_people():
    """隊員姓名：從 index.html 的「我的安排」資料讀 "n"。"""
    m = re.search(r"/\*PLAN_START\*/(.*?)/\*PLAN_END\*/", HTML, re.S)
    return set(re.findall(r'"n":\s*"([^"]+)"', m.group(1) if m else HTML))


def roster():
    """從 index.html 讀：姓名→(隊名, 棒次)、花名、女生名單。隊伍與棒次以「團隊名單」（DATA.groups 的 legs）為準，
    隊名取該隊第 1 棒在「我的安排」的隊名（和網站同一套規則）。"""
    team_of = {n: re.split(r"\s*第|・", t)[0] for n, t in re.findall(r'"n":\s*"([^"]+)",\s*"team":\s*"([^"]*)"', HTML)}
    who = {}
    for inner in re.findall(r"legs:\s*\[(.*?)\]", HTML):
        legs = [s.strip() for s in re.findall(r'["`]([^"`$<]+)', inner) if s.strip()]
        tn = team_of.get(legs[0], "") if legs else ""
        for k, n in enumerate(legs, 1):
            if tn:
                who[n] = (tn, k)
    g = re.search(r"const GOBI = \{(.*?)\};", HTML, re.S)
    nick = {n: v.split("・")[-1] for n, v in re.findall(r'"([^"]+)":"([^"]+)"', g.group(1))} if g else {}
    w = re.search(r"const WOMEN = new Set\(\[(.*?)\]\)", HTML, re.S)
    women = set(re.findall(r'"([^"]+)"', w.group(1))) if w else set()
    return who, nick, women


# 頒獎（12/2 領隊會議）：團體 A、B 組前 6 隊，C、D 組前 5 隊；個人 A–D 組男女前 10 名。組名照 2023 強哥文章的寫法。
AWARD_GROUPS = {"A": ("全馬", 6), "B": ("半馬", 6), "C": ("樂齡", 5), "D": ("初生之犢", 5)}
CN_NUM = "零一二三四五六七八九十"


def secs(t):
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})(?:\.\d+)?", str(t or "").strip())
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def gender_ranks(rows, women):
    """個人（一人一筆）在各組內，依成績分男女排名。只用來產生得獎名單；大會正式名次以大會公布為準。"""
    rank, groups = {}, {}
    for r in rows:
        ns = names(r)
        if len(ns) != 1 or secs(r.get("gunTime")) is None:
            continue
        sex = r.get("gender") or ("女" if ns[0] in women else "男")
        groups.setdefault((r.get("category"), sex), []).append(r)
    for (_, sex), lst in groups.items():
        lst.sort(key=lambda r: secs(r.get("gunTime")))
        for i, r in enumerate(lst, 1):
            rank[id(r)] = (sex, i)
    return rank


def award_text(keep, who, nick, women):
    teams, men, wom = [], [], []
    for r in keep:
        k = str(r.get("category") or "").strip()[:1]
        if k not in AWARD_GROUPS:
            continue
        gname, top = AWARD_GROUPS[k]
        ns = names(r)
        if len(ns) > 1:
            votes = {}
            for n in ns:
                if n in who:
                    votes[who[n][0]] = votes.get(who[n][0], 0) + 1
            pos = int(r["totalSort"]) if str(r.get("totalSort") or "").isdigit() else 0
            if votes and 0 < pos <= top:
                teams.append((k, pos, f"✧ **{gname}組 {max(votes, key=votes.get)} 第{CN_NUM[pos]}**"))
        elif r.get("gRank") and r["gRank"] <= 10:
            n, sex = ns[0], r.get("gSex")
            who_s = f"{n} {nick[n]}" if n in nick else n
            line = (k, r["gRank"], f"✧ {gname}{'女' if sex == '女' else '男'}子最速獎 **{who_s}**{'學姐' if sex == '女' else '學長'} 第{CN_NUM[r['gRank']]}")
            (wom if sex == "女" else men).append(line)
    if not (teams or men or wom):
        return ""
    out = ["✶**團體獎項**✶"] + [t for *_, t in sorted(teams)] + ["", "✶**個人獎項**✶"] + [t for *_, t in sorted(men)]
    if men and wom:
        out.append("")
    out += [t for *_, t in sorted(wom)]
    return "\n".join(out)


def get(cat, page):
    q = urllib.parse.urlencode({"code": CODE, "categoryName": cat, "nameOrNumber": "", "page": page, "pageSize": 30})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    return json.loads(body) if body.strip() else []


def names(r):
    return [s for s in re.split(r"[、,，/\s]+", str(r.get("name") or "")) if s]


def main():
    people = our_people()
    rows, ok = [], False
    for cat in CATS:
        seen = set()
        for page in range(1, 60):
            try:
                data = get(cat, page)
                ok = True
            except Exception as e:
                print("fetch failed", cat, page, e)
                break
            if not isinstance(data, list) or not data:
                break
            key = json.dumps(data[0], ensure_ascii=False, sort_keys=True)
            if key in seen:  # API 忽略 page 時會一直回同一頁
                break
            seen.add(key)
            for r in data:
                if isinstance(r, dict):
                    r["_cat"] = cat
            rows.extend(data)
            time.sleep(0.3)
    if not ok:  # 完全連不上：保留上一版，不覆寫
        return 0

    def ours(r):
        ns = names(r)
        hit = sum(n in people for n in ns)
        text = " ".join(str(r.get(k) or "") for k in ("name", "group"))
        return hit >= 2 or (len(ns) == 1 and hit == 1) or any(s in text for s in SCHOOL)

    # 各組總數：分開算「隊伍」（多人一筆）和「個人」（一人一筆）
    count = {}
    for r in rows:
        c = count.setdefault(r.get("category") or "", {"teams": 0, "people": 0})
        c["teams" if len(names(r)) > 1 else "people"] += 1

    who, nick, women = roster()
    gr = gender_ranks(rows, women)
    keep = []
    for r in rows:
        if ours(r):
            x = {k: r.get(k) for k in FIELDS}
            if id(r) in gr:
                x["gSex"], x["gRank"] = gr[id(r)]
            keep.append(x)
    # A 組（全馬）全部隊伍：給標兵戰情中心比對台大與政大每一棒（大會公開成績；政大由領隊在戰情中心選隊號）
    a_all = [[r.get("number"), r.get("name"), r.get("gunTime"), r.get("totalSort")] for r in rows if r.get("_cat") == CATS[0]]
    out = {"total": len(rows), "count": count, "records": keep, "award": award_text(keep, who, nick, women), "A": a_all}
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {}
    if {k: old.get(k) for k in out} == out:
        print("no change", len(rows), len(keep))
        return 0
    out["updated"] = datetime.now(TAIPEI).strftime("%m/%d %H:%M")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", len(rows), "records,", len(keep), "ours")
    return 0


if __name__ == "__main__":
    sys.exit(main())
