# 팀 프로젝트 AI 승률 예측

바깥 `AI승률예측모델`의 학습 결과를 독립 패키지로 통합했습니다. 원본 폴더나 football을 참조하지 않습니다. 학습된 XGBoost 깊이 2 모델, 18개 특징, 9,990경기 이력을 포함합니다. 이력 마지막 날짜는 2026-11-23입니다.

## 실행

프로젝트 루트(`src`, `requirements.txt`가 있는 폴더)에서 실행합니다.

```powershell
python -m pip install -r requirements.txt
python run_backend.py
```

문서: http://127.0.0.1:8064/docs

## API

| 경로 | 기능 |
|---|---|
| GET /api/v1/model/health | 모델 파일 존재 확인 |
| GET /api/v1/model/teams | 학습된 팀과 이력 마지막 날짜 |
| GET /api/v1/model/metrics | 저장된 평가 결과 |
| POST /api/v1/model/predict | 저장 모델로 직접 예측, 외부 API 키 불필요 |
| GET /api/v1/prediction/matches | 오늘·내일 실제 EPL 경기 목록, API 키 필요 |
| POST /api/v1/prediction/calculate | 경기 ID로 확률 계산·신규 완료 경기 반영·재학습 |

직접 예측 JSON 예시:

```json
{"home_team":"Arsenal","away_team":"Chelsea","date":"2026-12-05"}
```

경기 ID 예측 JSON:

```json
{"match_external_id":"Goal API에서 받은 실제 경기 ID"}
```

## 팀 프로젝트에 필요한 설정과 후속 연결

- 프로젝트 루트 `.env`에 `GOAL_API_KEY`를 설정합니다. 기존 `AI_API_KEY`도 자동 호환합니다. 키는 Git에 올리지 않습니다. 로컬 원본의 비밀키는 복사하지 않았습니다.
- 학습 환경과 같은 scikit-learn 1.9.1, XGBoost 3.4.1을 requirements에 고정했습니다. 설치 가능한 Python 환경이 필요합니다. 이번 검증 환경은 Python 3.14입니다.
- 기존 requirements의 `import bcrypt`는 pip 형식이 아니므로 올바른 의존성 목록으로 수정했습니다. 기존 서버와 Streamlit의 필수 패키지도 포함했습니다.
- 저장 모델 직접 예측에는 DB가 필요 없습니다. 회원·예측 선택 저장·포인트 지급에는 팀 프로젝트 PostgreSQL 설정 및 서비스 연결이 별도로 필요합니다. 테이블 자동 생성이나 기존 데이터 이전은 수행하지 않습니다.
- Streamlit 승부 예측 페이지는 원본에서 빈 틀입니다. 이 작업은 백엔드 통합이며, 그 페이지에서 위 API를 호출하고 결과를 표시하는 화면 연결은 별도로 필요합니다.
- 직접 예측 API의 `points`는 기존 확률 역수 정책 `round_half_up(10 / 확률)`입니다. 팀 계약 API의 `reward_points`는 기존 설계서의 고정 10점입니다. 실제 지급은 팀 백엔드에서 정책을 결정해야 합니다. 모델은 포인트를 지급하지 않습니다.
- 재학습은 경기 ID 예측 요청 시 신규 완료 경기가 발견되면 실행합니다. 별도 스케줄러는 등록하지 않았습니다. API 캐시·CSV·모델 폴더 쓰기 권한이 필요하며 Render에서는 영구 저장소를 연결해야 재배포 후에도 추가 학습 결과가 보존됩니다.
- 7일 경기 수·휴식일은 현재 포함된 EPL 기록 기준입니다. 컵·유럽대회 일정은 별도 데이터가 있어야 반영됩니다.
- 모델·통합 CSV는 Git에 포함하고 `.env`, 캐시 DB, 로그, 잠금파일, 백업 모델은 제외합니다. 이미 학습된 모델이므로 시작할 때 재학습하지 않습니다.

검증 명령:

```powershell
python -m unittest src.backend.prediction.test_predictor src.backend.prediction.test_team_contract
```
