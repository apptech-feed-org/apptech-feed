"""당첨자 정보 입력 구글폼을 미리 채운 링크로 만든다 -- 제출은 사용자가 확인하고 직접 누른다.

2026-11-19 지시: 당첨되면 구글폼 입력하는 것도 봇이 채워서 제출 직전까지 해 둔다(제출 전에 사용자가 검증).
같은 날 재지시: 이후 당첨 구글폼은 봇이 제출하고 보고한다(submit). 발표 글에 있던 폼이고, 필수 칸을 모두 채웠고,
한 쪽짜리이고, 로그인이 필요 없을 때만 낸다. 아니면 미리 채운 링크만 보낸다.
구글폼은 '미리 채운 링크'(viewform?usp=pp_url&entry.N=값)를 지원한다. 폼 화면의 FB_PUBLIC_LOAD_DATA_ 에서 질문·entry 번호를
읽고, ~/.apptech/profile.json 의 이름·휴대폰 등과 명단에서 찾은 내 아이디로 칸을 채운다. 링크를 여는 것만으로는 아무것도
제출되지 않는다. 모르는 칸(우편번호 등)은 비워 두고 알림에 '직접 채울 칸'으로 적는다.

  python claim_form.py <폼 주소> [--hit @내아이디(가림 포함)] [--shot 캡처.png]   미리 채운 링크·칸 출력(캡처는 선택)
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

import requests

PROFILE = Path.home() / ".apptech" / "profile.json"
FORM_RE = re.compile(r"https?://(?:forms\.gle/[\w-]+|docs\.google\.com/forms/(?:u/\d+/)?d/(?:e/)?[\w-]+(?:/viewform)?[^\s\"'<>)]*)")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36",
      "Accept-Language": "ko-KR,ko;q=0.9"}

# 질문 종류 (FB_PUBLIC_LOAD_DATA_ 의 item[3])
SHORT, PARAGRAPH, CHOICE, DROPDOWN, CHECKBOX, SCALE, GRID, SECTION, DATE, TIME, IMAGE, VIDEO, FILE = 0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13


# 봇이 채우면 안 되는 칸 (join/dm_check.SENSITIVE 와 같다. 이 파일은 명의3 PC 에 혼자 복사돼도 돌아야 해서 따로 둔다)
SENSITIVE = re.compile(r"주민\s*(?:등록)?\s*번호|외국인\s*등록|여권|계좌|은행명|예금주|카드\s*번호|cvc|비밀\s*번호|패스워드|password|인증\s*번호|신분증|통장|보안\s*카드", re.I)


def form_links(texts: list[str]) -> list[str]:
    """글들에서 구글폼 주소. 순서 유지, 중복 제거."""
    out = []
    for t in texts:
        for u in FORM_RE.findall(t or ""):
            u = u.rstrip(".,;")
            if u not in out:
                out.append(u)
    return out


def load_profile(path: Path = PROFILE) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def read_form(url: str, get=None) -> dict:
    """{"url": 최종 viewform 주소, "title", "desc", "items": [{"title","type","entry","options","required","desc"}]}. 실패하면 {}."""
    get = get or (lambda u: requests.get(u, headers=UA, timeout=30, allow_redirects=True))
    try:
        resp = get(url)
        page, final = resp.text, str(resp.url)
    except requests.RequestException:
        return {}
    m = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(.*?);\s*</script>", page, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return {}
    body = data[1] if len(data) > 1 and isinstance(data[1], list) else []
    items = []
    for it in (body[1] if len(body) > 1 and isinstance(body[1], list) else []):
        if not isinstance(it, list) or len(it) < 4:
            continue
        kind = it[3]
        for n, e in enumerate(it[4] or [] if len(it) > 4 else []):
            row_title = (e[3][0] if kind == GRID and len(e) > 3 and e[3] else "")
            items.append({"title": str(it[1] or "") + (f" [{row_title}]" if row_title else ""), "type": kind,
                          "entry": e[0], "options": [str(o[0]) for o in (e[1] or []) if o and o[0] != ""],
                          "required": bool(e[2]) if len(e) > 2 else False, "desc": str(it[2] or "")})
    hidden = dict(re.findall(r'<input type="hidden" name="(fvv|partialResponse|pageHistory|fbzx|submissionTimestamp)" value="([^"]*)"', page))
    action = re.search(r'<form action="(https://docs\.google\.com/forms/[^"]+/formResponse)"', page)
    base = re.sub(r"/viewform.*$", "/viewform", final.split("?")[0])
    if "/viewform" not in base:
        base = base.rstrip("/") + "/viewform"
    return {"url": base, "title": str(body[8] if len(body) > 8 else ""), "desc": str(body[0] or "") if body else "",
            "items": items, "hidden": {k: __import__("html").unescape(v) for k, v in hidden.items()},
            "action": action.group(1) if action else "",
            "pages": 1 + sum(1 for it in (body[1] if len(body) > 1 and isinstance(body[1], list) else [])
                             if isinstance(it, list) and len(it) > 3 and it[3] == SECTION),
            "email": bool(re.search(r'name="emailAddress"|type="email"', page)),
            "login": "accounts.google.com/ServiceLogin" in final or "accounts.google.com/v3/signin" in final}


_NICK_CACHE: dict[str, str] = {}


def yt_nickname(handle: str, prof: dict | None = None) -> str:
    """유튜브 @핸들의 채널 표시 이름(폼의 '유튜브 닉네임'). profile.json 의 "유튜브_닉네임": {"핸들": "이름"} 이 있으면
    그것을 쓰고, 없으면 채널 화면의 제목을 읽는다. 못 읽으면 ''."""
    fixed = ((prof or {}).get("유튜브_닉네임") or {}) if isinstance((prof or {}).get("유튜브_닉네임"), dict) else {}
    if fixed.get(handle) or fixed.get("@" + handle):
        return str(fixed.get(handle) or fixed.get("@" + handle))
    if handle in _NICK_CACHE:
        return _NICK_CACHE[handle]
    name = ""
    try:
        page = requests.get(f"https://www.youtube.com/@{handle}", headers=UA, timeout=30).text
        m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
        name = html.unescape(m.group(1)).strip() if m else ""
    except requests.RequestException:
        pass
    _NICK_CACHE[handle] = name
    return name


def _my_handle(hit: str, mine: list[str]) -> str:
    """명단에서 찾은 글자(가림 포함)와 맞는 내 아이디. 없으면 ''."""
    h = (hit or "").lstrip("@").lower()
    if not h:
        return ""
    for m in mine:
        if m.lower() == h:
            return m
        if "*" in h and len(h) == len(m) and all(a == "*" or a == b for a, b in zip(h, m.lower())):
            return m
        rx = "^" + re.escape(h).replace(r"\*", ".+") + "$"
        if "*" in h and re.match(rx, m.lower()):
            return m
    return ""


def answer(item: dict, prof: dict, hits: list[str], ids: dict) -> tuple[str | list[str], str]:
    """(넣을 값, 근거). 모르면 ('', 이유)."""
    if SENSITIVE.search(item["title"]):
        return "", "직접(주민번호·계좌 등 민감한 칸)"
    t = re.sub(r"\s+", "", item["title"]).lower()
    opts = item["options"]
    yt = [str(x).lstrip("@") for x in (ids.get("youtube") or [])] + [str(x).lstrip("@") for x in (prof.get("유튜브") or [])]
    ig = [str(x).lstrip("@") for x in (ids.get("instagram") or [])] + [prof.get("인스타", ""), prof.get("인스타_부계정", "")]
    yt, ig = [x for x in dict.fromkeys(yt) if x], [x for x in dict.fromkeys(ig) if x]
    hit_yt = next((m for h in hits for m in [_my_handle(h, yt)] if m), "")
    hit_ig = next((m for h in hits for m in [_my_handle(h, ig)] if m), "")
    if item["type"] in (CHOICE, DROPDOWN, CHECKBOX) and re.search(r"동의|활용|수집|이용", t):
        yes = [o for o in opts if re.search(r"^예|동의|네$|^네", o) and not re.search(r"아니|미동의|비동의|동의하지|거부", o)]
        if yes:
            return (yes[:1] if item["type"] == CHECKBOX else yes[0]), "개인정보 동의(경품 받으려면 필요)"
    if item["type"] in (FILE, IMAGE, VIDEO, SECTION, GRID, SCALE, TIME):
        return "", "직접(파일·표·시간 칸)"
    # 2026-11-19 지시: 유튜브 '닉네임'(채널 표시 이름, 예: 내채널)·유튜브 '아이디'(@핸들)·인스타 아이디를 칸 이름대로 구분한다
    yt_hint, ig_hint = re.search(r"유튜브|youtube|채널|구독", t), re.search(r"인스타|instagram|insta", t)
    acct = re.search(r"닉네임|아이디|계정|핸들|(?<![a-z])id(?![a-z])", t)
    # 플랫폼 말이 없는 '닉네임'·'아이디' 칸만 명단에서 찾은 계정 쪽으로 본다 ('이름'·'연락처' 칸은 여기 오지 않는다)
    plat = "ig" if ig_hint and not yt_hint else "yt" if yt_hint else (
        ("yt" if hit_yt and not hit_ig else "ig" if hit_ig else "") if acct else "")
    if plat or acct:
        if plat == "ig":
            v = hit_ig or (ig[0] if ig else "")
            return ("@" + v if v and "@" in item["title"] else v), "명단의 내 인스타 아이디" if hit_ig else "인스타 아이디(명단과 대조 안 됨)"
        if plat == "yt":
            h = hit_yt or (yt[0] if yt else "")
            if not h:
                return "", "직접(유튜브 계정 모름)"
            if re.search(r"주소|url|링크", t):
                return f"https://www.youtube.com/@{h}", "내 유튜브 채널 주소"
            if re.search(r"아이디|핸들|handle|@|id", t):
                return "@" + h, "내 유튜브 아이디(@핸들)"
            nick = yt_nickname(h, prof)
            if re.search(r"닉네임|채널명|채널이름|이름|별명|표시", t):
                return (nick, "내 유튜브 닉네임(채널 이름)") if nick else ("@" + h, "유튜브 닉네임을 못 읽어 @아이디로 적음")
            # '유튜브 계정' 처럼 어느 쪽인지 모르면 둘 다 적는다
            return (f"{nick}(@{h})" if nick else "@" + h), "유튜브 닉네임(@아이디)"
        return "", "직접(어느 계정인지 모름)"
    if re.search(r"이름|성함|성명|수령인|받는분", t) and not re.search(r"닉네임|채널|계정", t):
        return prof.get("이름", ""), "이름"
    if re.search(r"연락처|휴대|핸드폰|전화|번호", t):
        if re.search(r"숫자만|-\s*(?:없이|제외|빼고)|하이픈\s*(?:없이|제외)", item["title"] + item["desc"]):
            return prof.get("휴대폰_숫자", ""), "휴대폰(숫자만)"
        return prof.get("휴대폰_하이픈", "") or prof.get("휴대폰_숫자", ""), "휴대폰"
    if re.search(r"이메일|e-?mail|메일", t):
        return prof.get("이메일", ""), "이메일"
    if re.search(r"생년월일|생일", t):
        if item["type"] == DATE:
            return prof.get("생년월일_구분", ""), "생년월일"
        return (prof.get("생년월일_6자리", "") if re.search(r"6자리|yymmdd", t) else prof.get("생년월일_8자리", "")), "생년월일"
    if re.search(r"성별", t) and opts:
        g = prof.get("성별", "")
        pick = [o for o in opts if g and g in o]
        return (pick[0] if pick else ""), "성별" if pick else "직접(성별 칸)"
    if re.search(r"나이|연령", t):
        return prof.get("나이", ""), "나이"
    if re.search(r"주소|배송지", t) and not re.search(r"이메일|메일|url|링크|채널", t):
        # 2026-12-02: 프로필에 배송 주소(profile.json "주소")가 생겼다. 우편번호만 묻는 칸은 모르니 비운다.
        if re.search(r"우편번호", t):
            return "", "직접(우편번호)"
        return (prof.get("주소", ""), "주소(프로필)") if prof.get("주소") else ("", "직접(주소는 프로필에 없음)")
    return "", "직접(무슨 칸인지 모름)"


def prefill(form: dict, prof: dict, hits: list[str], ids: dict | None = None) -> dict:
    """{"link": 미리 채운 주소, "filled": [(칸, 값, 근거)], "blank": [(칸, 필수, 이유)], "title"}."""
    ids = ids or {}
    params: list[tuple[str, str]] = [("usp", "pp_url")]
    filled, blank = [], []
    for it in form.get("items") or []:
        val, why = answer(it, prof, hits, ids)
        if not val:
            blank.append((it["title"], it["required"], why))
            continue
        if it["type"] == DATE and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(val)):
            y, mo, d = str(val).split("-")
            params += [(f"entry.{it['entry']}_year", y), (f"entry.{it['entry']}_month", str(int(mo))),
                       (f"entry.{it['entry']}_day", str(int(d)))]
        else:
            for v in (val if isinstance(val, list) else [val]):
                params.append((f"entry.{it['entry']}", str(v)))
        filled.append((it["title"], val if isinstance(val, str) else ", ".join(val), why))
    return {"link": form["url"] + "?" + urlencode(params), "filled": filled, "blank": blank, "title": form.get("title", ""),
            "params": params[1:], "_form": form, "email_value": prof.get("이메일", "")}


def submit_blocker(pre: dict) -> str:
    """자동 제출하면 안 되는 이유. 내도 되면 ''."""
    f = pre.get("_form") or {}
    if not pre.get("from_post"):
        return "발표 글에 없던 폼 주소(Claude 가 찾은 것) -- 확인 후 직접"
    if any(req for _t, req, _w in pre.get("blank") or []):
        return "필수 칸을 다 못 채움: " + ", ".join(t for t, req, _w in pre["blank"] if req)
    if any(SENSITIVE.search(str(i.get("title"))) for i in f.get("items") or []):
        return "주민번호·계좌 같은 민감한 정보를 묻는 폼"
    if f.get("pages", 1) > 1:
        return "여러 쪽짜리 폼"
    if f.get("login"):
        return "로그인이 필요한 폼"
    if not (f.get("action") and f.get("hidden", {}).get("fbzx")):
        return "제출 주소를 못 읽음"
    if any(re.search(r"동의", t) and re.search(r"직접", why) for t, _r, why in pre.get("blank") or []):
        return "동의 칸을 못 채움"
    return ""


def submit(pre: dict, post=None) -> tuple[bool, str]:
    """미리 채운 값으로 폼을 제출한다. (성공 여부, 한 줄 설명). 제출 화면의 '응답이 기록되었습니다' 로 성공을 본다."""
    f = pre["_form"]
    data = list(pre["params"]) + [(k, v) for k, v in f.get("hidden", {}).items()]
    if f.get("email") and pre.get("email_value"):
        data.append(("emailAddress", pre["email_value"]))
    post = post or (lambda url, d: requests.post(url, data=d, headers={**UA, "Referer": f["url"]}, timeout=30))
    try:
        resp = post(f["action"], data)
    except requests.RequestException as exc:
        return False, f"전송 오류 {exc.__class__.__name__}"
    text = getattr(resp, "text", "") or ""
    if getattr(resp, "status_code", 0) == 200 and re.search(
            r"응답이 기록되었습니다|response has been recorded|freebirdFormviewerViewResponseConfirmationMessage|vHW8K", text):
        return True, "응답 기록됨"
    if "accounts.google.com" in str(getattr(resp, "url", "")):
        return False, "로그인 필요"
    return False, f"확인 못 함(HTTP {getattr(resp, 'status_code', '?')})"


def screenshot(link: str, out: Path) -> bool:
    """미리 채운 폼을 헤드리스 크롬으로 열어 캡처만 한다(제출 버튼은 누르지 않는다). 성공하면 True."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", headless=True)
            try:
                pg = b.new_page(viewport={"width": 900, "height": 1400}, locale="ko-KR")
                pg.goto(link, wait_until="networkidle", timeout=60000)
                pg.screenshot(path=str(out), full_page=True)
            finally:
                b.close()
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"캡처 실패: {exc}", file=sys.stderr)
        return False


def claim_prefill(texts: list[str], hits: list[str], ids: dict | None = None, link: str = "", prof: dict | None = None) -> dict:
    """당첨 글들(또는 주어진 link)의 첫 구글폼을 읽어 미리 채운다. 폼이 없거나 못 읽으면 {}."""
    for u in ([link] if link and FORM_RE.match(link) else []) + form_links(texts):
        form = read_form(u)
        if form.get("items"):
            out = prefill(form, prof if prof is not None else load_profile(), hits, ids)
            out["form"] = u
            out["from_post"] = u in form_links(texts)    # 발표 글에 적혀 있던 폼인지 (자동 제출 조건)
            return out
    return {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--hit", action="append", default=[])
    ap.add_argument("--shot", default="")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        import winner_check
        ids = winner_check.MY_IDS
    except Exception:  # noqa: BLE001
        ids = {}
    got = claim_prefill([], a.hit, ids, link=a.url)
    if not got:
        print("폼을 읽지 못했습니다")
        return 1
    print(got["title"])
    for t, v, why in got["filled"]:
        print(f"  채움  {t}: {v}  ({why})")
    for t, req, why in got["blank"]:
        print(f"  비움  {t}{' (필수)' if req else ''}: {why}")
    print(got["link"])
    if a.shot:
        print("캡처:", screenshot(got["link"], Path(a.shot)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
