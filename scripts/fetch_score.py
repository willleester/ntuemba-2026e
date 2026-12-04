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


def our_people():
    """隊員姓名：從 index.html 的「我的安排」資料讀 "n"。"""
    html = open("index.html", encoding="utf-8").read()
    m = re.search(r"/\*PLAN_START\*/(.*?)/\*PLAN_END\*/", html, re.S)
    return set(re.findall(r'"n":\s*"([^"]+)"', m.group(1) if m else html))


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

    keep = [{k: r.get(k) for k in FIELDS} for r in rows if ours(r)]
    out = {"total": len(rows), "count": count, "records": keep}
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
