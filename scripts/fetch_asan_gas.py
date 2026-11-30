#!/usr/bin/env python3
"""아산페이 가맹점 중 주유소/충전소만 뽑고, '정책수당 전용' 문구가 있는 곳은 제외한다.

데이터: 한국조폐공사_통합_가맹점기본정보 (https://www.data.go.kr/data/15119539/openapi.do)
사용법:
    export DATA_GO_KR_KEY='공공데이터포털 일반 인증키(Decoding)'
    python3 scripts/fetch_asan_gas.py
결과: data/gas_stations.json, data/gas_stations.csv, data/excluded_policy_only.csv
"""
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://apis.data.go.kr/B190001/localFranchisesV3/franchiseV3"
ASAN_CODE = "44200"  # 충청남도 아산시 (법정동코드 앞 5자리)
PER_PAGE = 1000

# 표준산업분류: 47711 차량용 주유소 운영업, 47712 차량용 가스 충전업
GAS_KSIC = ("47711", "47712")
GAS_NAME = re.compile(r"주유소|충전소|오일뱅크|에너지|SK네트웍스|GS칼텍스|S-?OIL|에쓰오일|알뜰", re.I)
POLICY_ONLY = re.compile(r"정\s*책\s*수\s*당\s*전\s*용")

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")


HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json",
}


def build_url(key, page, attempt):
    """웹 방화벽에 막힐 때를 대비해 시도마다 조금씩 다른 형태로 요청한다."""
    q = [
        ("page", page),
        ("perPage", PER_PAGE),
        ("returnType", "JSON"),
        ("cond[usage_rgn_cd::EQ]", ASAN_CODE),
    ]
    # 1·3번째: 대괄호·콜론을 그대로 / 2·4번째: 퍼센트 인코딩
    safe = "[]:" if attempt % 2 == 0 else ""
    qs = urllib.parse.urlencode(q, safe=safe)
    return f"{API}?serviceKey={urllib.parse.quote(key, safe='')}&{qs}"


def fetch_page(key, page):
    body, status = "", None
    for attempt in range(4):
        url = build_url(key, page, attempt)
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as r:
                status, body = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            status, body = None, f"{type(e).__name__}: {e}"
        try:
            return json.loads(body)
        except ValueError:
            pass
        print(f"  page {page} 응답 오류 (시도 {attempt + 1}/4, HTTP {status})", file=sys.stderr)
        if attempt < 3:
            time.sleep(2 ** attempt)
    hint = explain(body)
    sys.exit(f"공공데이터포털 응답을 읽지 못했습니다 (HTTP {status}).\n"
             f"{hint}\n응답 내용(앞부분): {body[:400].replace(key, '***')}")


def explain(body):
    if "Web firewall" in body:
        return "→ 조폐공사 서버의 웹 방화벽이 요청을 막았습니다. 잠시 뒤 다시 실행해 보고, 계속되면 알려 주세요."
    if "SERVICE_KEY_IS_NOT_REGISTERED" in body or "등록되지 않은" in body:
        return ("→ 인증키가 아직 활성화되지 않았거나 잘못 입력되었습니다. 활용신청 승인 후 1~2시간 기다리거나, "
                "마이페이지의 '일반 인증키(Decoding)' 값을 그대로 다시 저장해 주세요.")
    if "SERVICE_ACCESS_DENIED" in body or "Forbidden" in body:
        return "→ 이 API(한국조폐공사_통합_가맹점기본정보)에 대한 활용신청이 승인되었는지 확인해 주세요."
    if "LIMITED_NUMBER_OF_SERVICE_REQUESTS" in body:
        return "→ 하루 호출 한도를 넘었습니다. 내일 다시 실행해 주세요."
    if not body.strip():
        return "→ 빈 응답입니다. 보통 인증키가 아직 활성화되지 않은 경우입니다. 1~2시간 뒤 다시 실행해 주세요."
    return "→ 아래 응답 내용을 확인해 주세요."


def fetch_all(key):
    rows, page = [], 1
    while True:
        res = fetch_page(key, page)
        data = res.get("data") or []
        rows.extend(data)
        total = res.get("matchCount") or res.get("totalCount") or 0
        print(f"page {page}: {len(data)}건 (누적 {len(rows)}/{total})", file=sys.stderr)
        if not data or len(rows) >= total:
            return rows
        page += 1


def is_gas_station(r):
    ksic = str(r.get("ksic_cd") or "")
    if ksic.startswith(GAS_KSIC):
        return True
    name = f"{r.get('frcs_nm') or ''} {r.get('qr_reg_conm') or ''}"
    return bool(GAS_NAME.search(name)) and ("주유" in name or "충전" in name or ksic.startswith("477"))


def is_active(r):
    return str(r.get("bzmn_stts") or "") != "03" and str(r.get("frcs_reg_se") or "") != "03"


def has_policy_only(r):
    return any(POLICY_ONLY.search(str(v)) for v in r.values() if isinstance(v, str))


def to_float(v):
    try:
        f = float(v)
        return f if f else None
    except (TypeError, ValueError):
        return None


def main():
    key = (os.environ.get("DATA_GO_KR_KEY") or "").strip()
    if not key:
        sys.exit("DATA_GO_KR_KEY 환경변수에 공공데이터포털 인증키를 넣어 주세요.")
    if "%" in key:  # Encoding 키를 넣은 경우 → Decoding 키로 바꿔 사용
        key = urllib.parse.unquote(key)

    rows = fetch_all(key)
    gas = [r for r in rows if is_gas_station(r) and is_active(r)]

    kept, excluded, seen = [], [], set()
    for r in gas:
        if has_policy_only(r):
            excluded.append(r)
            continue
        # 같은 매장이 카드/모바일/지류로 여러 번 나오므로 사업자번호+주소로 묶는다
        k = (r.get("brno"), r.get("frcs_addr"))
        if k in seen:
            continue
        seen.add(k)
        kept.append({
            "name": (r.get("frcs_nm") or "").strip(),
            "addr": " ".join(x for x in [r.get("frcs_addr"), r.get("frcs_dtl_addr")] if x).strip(),
            "tel": r.get("frcs_rprs_telno") or "",
            "ksic": r.get("ksic_cd_nm") or r.get("ksic_cd") or "",
            "emd": r.get("emd_nm") or "",
            "lat": to_float(r.get("lat")),
            "lng": to_float(r.get("lot")),
        })

    kept.sort(key=lambda x: (x["emd"], x["name"]))
    os.makedirs(OUT_DIR, exist_ok=True)
    meta = {
        "source": "한국조폐공사_통합_가맹점기본정보 (data.go.kr 15119539)",
        "region": "충청남도 아산시",
        "fetched_at": time.strftime("%Y-%m-%d %H:%M"),
        "count": len(kept),
        "excluded_policy_only": len({(r.get("brno"), r.get("frcs_addr")) for r in excluded}),
    }
    with open(os.path.join(OUT_DIR, "gas_stations.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "stations": kept}, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT_DIR, "gas_stations.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kept[0].keys()) if kept else ["name"])
        w.writeheader()
        w.writerows(kept)
    with open(os.path.join(OUT_DIR, "excluded_policy_only.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "addr"])
        for r in excluded:
            w.writerow([r.get("frcs_nm"), r.get("frcs_addr")])

    no_coord = sum(1 for s in kept if s["lat"] is None)
    print(f"아산시 가맹점 {len(rows)}건 → 주유소/충전소 {len(gas)}건 → 표시 {len(kept)}곳 "
          f"(정책수당 전용 제외 {meta['excluded_policy_only']}곳, 좌표 없음 {no_coord}곳)")


if __name__ == "__main__":
    main()
