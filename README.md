# 아산페이 주유소 지도

아산페이 가맹점 가운데 주유소·LPG 충전소만 모아, **'정책수당 전용' 문구가 없는 곳**만 지도(`index.html`)에 표시합니다.

## 데이터

- 출처: [한국조폐공사_통합_가맹점기본정보](https://www.data.go.kr/data/15119539/openapi.do) (공공데이터포털 오픈API, 위경도 포함)
- 아산시(사용처지역코드 `44200`) 가맹점 전체를 받은 뒤 아래 기준으로 거릅니다.
  - 주유소·충전소: 표준산업분류 `47711`(주유소), `47712`(가스 충전) 또는 상호에 '주유/충전'이 들어간 곳
  - 폐업(`bzmn_stts=03`)·가맹 해지(`frcs_reg_se=03`) 제외
  - 어느 항목에든 `정책수당 전용`(띄어쓰기 무관)이 들어 있으면 제외 → `data/excluded_policy_only.csv`에 따로 기록
  - 같은 매장(사업자번호+주소)이 카드/모바일/지류로 중복되면 하나로 합침

## 갱신 방법

1. 공공데이터포털에서 위 API **활용신청** 후 일반 인증키(Decoding)를 발급받습니다.
2. 둘 중 하나로 실행합니다.
   - **GitHub Actions**: 저장소 Settings → Secrets and variables → Actions에 `DATA_GO_KR_KEY`로 키를 저장하고,
     Actions 탭에서 "아산페이 주유소 데이터 갱신"을 실행합니다. (이후 매주 월요일 자동 갱신)
   - **내 컴퓨터**:
     ```bash
     export DATA_GO_KR_KEY='발급받은 키'
     python3 scripts/fetch_asan_gas.py
     ```
3. 지도 보기: `python3 -m http.server` 후 http://localhost:8000 접속 (또는 GitHub Pages로 공개)
