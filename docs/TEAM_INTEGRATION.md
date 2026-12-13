# 1차 팀 통합

통합 앱은 service.main:app 하나로 실행합니다. 로컬에서는 AI_MODE=stub, DISABLE_EXTERNAL_AI=1을 사용합니다. 이 조합에서 기존 /api/tarot/reading은 통합 앱의 기존 차단 정책대로 503을 반환합니다. 새 리딩은 외부 호출 없이 기본 해석으로 동작합니다. 강제 차단 플래그 없이 stub만 설정하면 구 API도 여섯 필드의 체험 응답을 냅니다. blocked 및 알 수 없는 모드는 외부 호출을 거부합니다. 정상 Gemini 모드의 구 API도 이제 공통 모듈의 시간·시도 제한을 따릅니다.

## 웹 진입

/demo의 추천 버튼과 /course, /course/, /course/index.html은 통합 앱에서 /?reading=date로 연결합니다. 첫 화면에서 프로필을 강요하지 않습니다. 이전 데모의 질문과 조언은 브라우저 저장소로 넘기지 않습니다. 데이트 배열은 새로 선택합니다. 기존 course-recommendation 원본은 팀 기여와 추후 계약 검토를 위해 유지하며 통합 앱에서 별도로 실행하지 않습니다.

## 데이트 API

POST /api/reading/guest/date, /api/reading/date, /api/service/date의 기존 request 객체에 선택 항목을 붙입니다. 예시는 전체 본문 중 request 부분입니다.

~~~json
{"budget_krw":30000,"time_min":240,"companion":"lover","preferred_activity":"walk","mandatory_fields":["preferred_activity"],"region":"서울 성수동","food":"한식"}
~~~

- region은 최대 50자 일반 문자입니다. 지역의 존재 여부는 검사하지 않습니다. food는 한식·양식·일식·중식 중 하나입니다. 미선택은 생략하거나 null로 보냅니다.
- 예산은 1인당 원, 시간은 이동 포함 분입니다. 필수 조건은 자동 완화하지 않습니다. 활동·분위기 일치 후 음식 선택이 있으면 식사 포함 코스를 우선 정렬합니다. 구체 음식은 검색어에만 쓰며 메뉴·위치 일치를 보장하지 않습니다. 카탈로그 조건 안에서 AI가 최종 후보를 선택할 수 있습니다.
- 지역이나 음식이 있으면 date에 region, food, places_verified=false, search_notice, links가 추가됩니다. 지역이 없으면 links는 빈 객체입니다. google_maps는 지역과 활동, place_search는 지역과 음식, exhibition_search는 전시 선택 시 공식 일정 검색입니다. 서비스는 지도 API를 호출하지 않습니다. 링크를 열 때만 해당 검색어가 검색 서비스로 전달됩니다. 현재 활동은 일반 예시이며 실제 방문 가능 여부나 가격은 확인해야 합니다.
- 입력 오류는 422와 error.details.fields, 후보 없음은 200과 NO_MATCH입니다. 후보가 없으면 AI를 호출하지 않습니다. 입력 지역·음식 원문은 AI 요청에 직접 넣지 않습니다. 장소 후보 이름에 지역이나 업종이 포함될 수 있습니다.

## 팀 Lambda와의 경계

원본의 region, food 및 links 키와 입력 검증 후 오류를 구분하는 방식을 적용했습니다. 원본의 activities 배열은 통합 화면의 단일 preferred_activity와 저장된 선호로 처리합니다. 내향·외향을 연애 성향에서 추출하지 않습니다. 구간 예산은 숫자로 자동 변환하지 않습니다. Lambda의 statusCode/body와 success/recommendation/links 또는 error는 로컬 모의 계약 검사에 남겨 두고 웹에서는 기존 FastAPI 응답을 유지합니다. Lambda의 자유문이 비용·장소·일정을 대체하지 않습니다.

실제 배포 전에는 Lambda의 독립 생성 호출과 원문 오류 로그를 제거하고 검증된 후보 ID만 주고받도록 계약을 합의해야 합니다. EC2 권한·호출 한도, RDS 카탈로그, S3 공유 이미지 출처, 대화 토큰 재사용과 다중 프로세스 대응은 이번 범위 밖입니다.

## 검증

프로젝트 루트에서 python -m pytest 및 python tests/js/run_browser_checks.py, python -m pip check를 실행합니다. 브라우저 러너는 보고 수신 후 Chrome 종료 대기에서 발생하던 예외가 나머지 검사 결과까지 가리지 않도록 각 검사 기능과 종료 상태를 따로 출력합니다. 어느 쪽이든 실패하면 종료 코드 1을 반환합니다. 종료 확인 실패 시 해당 임시 프로필을 지우지 않으며 PID를 표시합니다. 프로세스 종료가 지연된 근본 원인은 확정되지 않았습니다.


## 짧은 일정과 지도 연결

POST /api/date/preview에 request 내부 필드만 보내면 count, notes, closest가 반환됩니다. 성향·카드는 순위만 바꾸므로 미리보기에는 프로필·카드·고민이 필요 없습니다. 0건일 때 실제 리딩과 지도 호출을 하지 않습니다. 권장 변경은 사용자가 직접 선택합니다.

기존 14개 일정에서 60분 코스는 0개, 90~120분 내 가능한 코스는 최대 1개였습니다. cat-1.1.0은 한 장소 일정 11개를 더합니다. 한 장소인 경우 세 카드가 같은 활동에 서로 다른 관점을 제공하며 비용은 한 번만 합산합니다. 400분짜리 나들이를 위해 420분을 선택지에 추가했습니다.

같은 카탈로그 판단 함수로 이전 14개와 현재 25개를 비교했습니다. 예산 0·5천·1만·2만·3만·5만원 × 시간 60·90·120·180·240·360분 × 동행 4종(미지정 포함) × 활동 8종(없음 포함) × 분위기 5종(없음 포함)입니다. 선택한 활동과 분위기를 모두 필수로 가정하면 5,760개 중 빈 결과는 3,800개에서 2,971개로 줄었습니다. 이용 로그나 실제 실패율이 아닙니다.

- 별도 키 없이 서울숲 또는 세종호수공원을 입력하고 산책을 선택하면 해당 공원 산책 활동에 두 지점을 표시합니다. 출처는 [서울시 서울숲 안내](https://parks.seoul.go.kr/park/detailView.do?key=2604070019&pIdx=5&tabTarget=2)와 [한국관광공사 세종호수공원 안내](https://access.visitkorea.or.kr/ms/detail.do?cotId=2d6859e7-f89f-4ede-8f9d-4b4cfc81a1ae)입니다. 순서와 시간은 계획 예시입니다. 다른 지역도 단계별 검색 링크를 사용할 수 있습니다.
- 실시간 검색을 사용하려면 [카카오 로컬 키워드 검색](https://developers.kakao.com/docs/ko/local/dev-guide)을 사용할 수 있는 REST API 키를 통합 작업 폴더의 .env에 KAKAO_REST_API_KEY 항목으로 설정한 뒤 재시작합니다. 키는 브라우저에 제공하지 않습니다. GET /api/service/options의 map_enabled가 true일 때 입력 화면의 선택 항목이 나타납니다.
- POST /api/reading/date 및 /api/reading/guest/date에서 request.use_map=true이면 지역 검색 첫 결과를 기준으로 반경 700m 내 활동 키워드를 최대 3개 조회합니다. 선택한 기준점과 다른 장소일 수 있으므로 결과의 기준 장소와 주소를 확인하세요. 단순 규칙 API /api/service/date는 검색 링크만 제공합니다.
- date.map_status는 guide, search_only, matched, empty, unavailable 중 하나입니다. date.course.steps[].place.source는 guide, kakao, search를 구분합니다. 검색 실패 시 예산·시간을 유지한 활동과 링크만 표시합니다. 후보 이름은 기존 date_candidates에만 추가되며 별도 Gemini 생성은 없습니다. 예상 비용과 이동 시간은 카탈로그 값입니다. 실시간 가격·운영 여부·도보 경로는 검증하지 않습니다.
- 공개 전에는 외부 호출량 제한과 토큰 재사용 방지, 검색 결과의 주소·업종 일치 검증, 모호한 기준점 선택 UX가 필요합니다. AI 실제 응답 및 실시간 검색 결과는 오프라인 모의 검사와 구분합니다.
