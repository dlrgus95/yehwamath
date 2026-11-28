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


def fetch_page(key, page):
    q = {
        "serviceKey": key,
        "page": page,
        "perPage": PER_PAGE,
        "returnType": "JSON",
        "cond[usage_rgn_cd::EQ]": ASAN_CODE,
    }
    url = API + "?" + urllib.parse.urlencode(q)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            if attempt == 3:
                raise
            print(f"  page {page} 재시도 ({e})", file=sys.stderr)
            time.sleep(2 ** attempt)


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
    key = os.environ.get("DATA_GO_KR_KEY")
    if not key:
        sys.exit("DATA_GO_KR_KEY 환경변수에 공공데이터포털 인증키를 넣어 주세요.")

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
