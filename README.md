# 스마트 빌딩 정책 실험

프로젝트 최상위 폴더에서 PowerShell을 열고 실행합니다. 이 PC에서는 기본 Python과 `sb-research` 환경을 자동으로 연결합니다.

다른 실험에 연결하려면 [시뮬레이션 코드 설명과 재사용 방법](SIMULATION.md)과 [5스텝 실행 예제](simulation_example.py)를 참고하세요.

## 브라우저에서 결과 보기

프로젝트 폴더의 [dashboard.cmd](dashboard.cmd)를 더블클릭하거나 `python -m experiment dashboard`를 실행합니다. 브라우저에서 [로컬 대시보드](http://127.0.0.1:8765/)가 열립니다. 실행 중인 실험과 별개로 작동하며 이 PC의 결과 파일만 읽습니다. 창에서 `Ctrl+C`를 누르면 웹 서버를 종료합니다.

- 기후와 기간이 만나는 칸을 누르면 해당 시나리오의 에너지 구성과 시계열이 표시됩니다. 비교 지표를 평균 보상, 에너지, 재실 중 온도 이탈, 실내 온도, 정책 실행 시간으로 바꿀 수 있습니다.
- [방별 온도](http://127.0.0.1:8765/#rooms)를 열고 시각이나 스텝 번호를 입력하거나 슬라이더를 움직이면 모든 방의 온도가 바뀝니다. 방을 클릭해 최대 4개 방의 온도 곡선을 비교할 수 있습니다. **제어 전**은 스텝 시작 시각, **제어 후**는 종료 시각입니다. `zones.csv`의 두 온도를 각각 °C로 변환해 소수 둘째 자리까지 표시합니다. **방별 온도 CSV 저장**은 선택한 시나리오 전체의 저장된 스텝별 전후 시각과 모든 방의 전후 온도를 내보냅니다. HTML 저장본에서도 사용할 수 있습니다.
- **평면도 재생**에서 ▶ 재생을 누르면 현재 위치부터 매 스텝을 순서대로 표시합니다. 초당 1·2·4·8·16스텝을 선택할 수 있습니다. 마지막 스텝에서 정지하며 다시 재생하면 처음부터 시작합니다. 시점이나 시나리오를 바꾸면 재생이 멈춥니다. 전체 평면도와 층별 확대, 온도표를 전환할 수 있습니다. 방 안의 윗줄은 방 번호, 아랫줄은 온도(°C)입니다. 16°C 이하와 28°C 이상에서는 색상이 고정됩니다.
- **쾌적 온도 범위**는 표시 시각의 난방 하한과 냉방 상한입니다. 방별 그래프의 연녹색 영역도 같은 기준입니다. 제어 후는 `zones.csv`의 해당 스텝 보상 기준을, 제어 전은 직전 스텝의 종료 기준을 사용합니다. 첫 시작 시각은 첫 제어 때 갱신된 VAV 설정을 `observations.csv`에서 읽습니다. 기준이 없으면 기록 없음으로 표시합니다. 방 개수는 재실 여부와 관계없이 선택한 층의 온도표 값으로 집계하며 경계값을 포함합니다.
- 평면도는 해당 시나리오의 `floor_plan.npy`에서 벽과 출입구를, `zone_map.npy`에서 방 경계를 읽습니다. NumPy와 SciPy로 층 전체의 상하좌우 연결 영역을 먼저 구한 뒤 층별로 나눕니다. 두 파일이 없거나 방 번호가 일치하지 않으면 온도표만 제공합니다. 저장본을 볼 때는 별도 설치가 필요 없습니다.
- **그래프 축 조절**에서 시간축을 전체 기간, 7일, 1일, 12시간, 6시간, 1시간 중 선택합니다. 그래프를 좌우로 드래그하면 선택한 구간이 확대되고, 클릭하면 해당 스텝으로 이동합니다. 시간축의 ＋와 −는 현재 스텝을 중심으로 확대·축소합니다. 세로축 최솟값과 최댓값을 입력하고 **적용**을 누르면 현재 지표의 범위가 고정됩니다. **자동**은 세로축을, **축 초기화**는 시간축과 현재 지표의 세로축을 함께 복원합니다. 표시 범위는 원본 데이터나 통계에 영향을 주지 않습니다.
- 다른 그래프의 시각은 스텝 시작 시각이고 평균 온도 곡선은 제어 후 구역 평균입니다. 상단의 시나리오 평균 실내 온도는 공식 요약의 센서 평균입니다. 재실 이탈 시간은 각 재실 구역의 기준 온도 이탈 시간을 합산합니다.
- 그래프를 누르거나 스텝 번호를 입력합니다. **관측 · 행동 · 설비 보기**에서 전후 관측, 정책 출력과 실제 장치 명령, 구역별 온도와 설비 상태를 조회합니다. 첫 스텝은 0입니다.
- 상단 성능 지표는 완료된 평가를 사용합니다. 일부 저장된 시나리오는 파란색으로 진행률을 표시하고 마지막 체크포인트까지만 읽습니다. 화면을 열어 두면 60초마다 갱신합니다. 이전 실험 중 전환 로그가 없는 경우 요약만 표시합니다.
- 결과표의 기후와 상태 필터, 열 제목 정렬은 CSV 저장에도 적용됩니다. 원본 실험 파일은 바뀌지 않습니다.

서버 없이 열 수 있는 [HTML 저장본](analysis/dashboard.html)에는 생성 시점의 비교표와 스텝별 시계열이 포함됩니다. 최신 Chrome이나 Edge에서 열 수 있습니다. 센서와 장치별 상세 조회 및 자동 갱신은 로컬 서버에서 제공합니다. 저장본을 다시 만들 때는 `python -m experiment dashboard --export analysis/dashboard.html`을 실행하세요.

## OnlineCriticalPI 정책 실행

[online_critical_pi](policies/online_critical_pi.py)는 첨부된 `OnlineCriticalPI`를 프로젝트의 `Policy`로 연결합니다. 공식 `PIDWaterResetPolicy`를 상속하므로 이 프로젝트의 `neurips-2026-smart-buildings` 폴더가 필요합니다. 각 시나리오에서 초기 이득은 Kp 0.10, Ki 0.005입니다. 24스텝마다 구역별로 최근 유효 표본 최대 576개를 확인하고, 144개 이상이며 변화량과 적합도 등 조건을 충족할 때만 이득을 갱신합니다.

애틀랜타 첫 시나리오에서 480스텝을 평가하려면 다음 명령을 실행합니다.

```powershell
python -m experiment evaluate --scenario scenarios/seed_100425/atlanta_1 --policies online_critical_pi --steps 480
```

48개 시나리오를 시작하거나 이어서 실행할 때는 다음 명령을 사용합니다.

```powershell
python -m experiment batch --seed 100425 --policy online_critical_pi
```

상태 확인은 같은 명령에 `--status`를 붙입니다. 결과는 `results/batch_seed_100425_online_critical_pi/`에 분리됩니다. 체크포인트에는 PI 적분값, 수집한 표본, 조정된 이득이 함께 저장됩니다. 기본 배치 명령은 기존 `eco_pi`를 유지합니다.

대시보드에서 해당 실험을 선택하고 **관측 · 행동 · 설비 보기 → 정책 판단**을 열면 `decisions.csv`의 스텝별 상태를 확인할 수 있습니다. `active_vavs`는 현재 PI 제어 중인 VAV 수, `adapted_vavs`는 한 번이라도 이득을 추정한 VAV 수입니다. `mean_adapted_kp`와 `mean_adapted_ki`는 이득을 추정한 VAV만 집계하며, 처음 추정하기 전에는 비어 있습니다. 정책의 요일 판단을 따라 주말은 `holiday`로 표시합니다.

## seed_100425 전체 실험과 이어서 실행하기

프로젝트 폴더에서 아래 명령을 실행합니다. 중간에 `Ctrl+C`로 중단하거나 프로그램이 종료되면 **동일한 명령**으로 재개합니다.

```powershell
python -m experiment batch
```

기본 정책은 [eco_pi](policies/eco_pi.py)입니다. [seed_100425](scenarios/seed_100425/) 아래 48개 시나리오를 기간 번호별로 묶어 평가합니다. 한 기간의 여섯 기후를 모두 마친 뒤 다음 번호로 넘어갑니다. 한 시나리오는 5분 간격으로 30일간 8,640스텝이며 총 414,720스텝입니다. 새 시나리오마다 정책과 환경을 초기화합니다.

기본값은 `--workers 2`입니다. 같은 기간에 최대 두 기후를 별도 프로세스에서 실행합니다. 예를 들어 `atlanta_1`과 `denver_1`을 함께 시작하고, 하나가 끝나면 다음 기후인 `fairbanks_1`을 시작합니다. `singapore_1`을 포함해 첫 기간의 여섯 기후가 모두 끝날 때까지 `atlanta_2`는 시작하지 않습니다. 프로세스마다 수치 연산 라이브러리의 스레드 수를 1로 설정합니다.

[병렬 실행 검증 보고서](analysis/parallel_check/README.md)에서 두 기후의 실행 시간과 기존 결과 비교를 확인할 수 있습니다.

실행 중에 순서를 변경했다면 기존 창에서 `Ctrl+C`로 중단하고 같은 명령을 다시 실행하세요. 완료된 시나리오는 건너뛰고, 일부만 진행한 시나리오는 새 순서에서 해당 차례가 되면 체크포인트부터 재개합니다.

진행 상황은 실행 중에도 다른 PowerShell 창에서 조회할 수 있습니다.

```powershell
python -m experiment batch --status
```

- 관측, 행동, 보상, 건물 상태는 매 스텝 기록합니다. 복원용 체크포인트는 기본 **12스텝(시뮬레이션 1시간)**마다 저장합니다. 시나리오가 끝나거나 `--max-steps` 한도에 도달해도 저장합니다.
- 시뮬레이터가 스텝 경계에서 복원 상태를 복사한 뒤 별도 스레드가 압축과 저장을 처리합니다. 기후별로 한 번에 하나만 저장하며, 마지막 저장이 끝나야 해당 시나리오를 완료 처리합니다. `--status`는 저장을 마쳐 복원할 수 있는 스텝을 표시합니다.
- 병렬 실행 중 `Ctrl+C`를 한 번 누르면 각 작업이 현재 스텝을 마치고 저장하도록 요청합니다. 종료 메시지가 나올 때까지 기다리세요. 강제 종료 시 각 기후의 마지막 저장 지점 이후 기록을 정리하고 다시 계산합니다. 저장 도중 종료하면 재계산 구간이 12스텝보다 길어질 수 있습니다.
- `results/batch_seed_100425_eco_pi/seed_100425/<기후>/eco_pi/`에 상세 로그가 쌓입니다. 완료 시 `summary.json`을 마지막에 게시하고 임시 복원 파일을 정리합니다. 완료된 시나리오는 건너뜁니다.
- 진행 중에는 `checkpoint-<스텝 번호>.bin`, `history.bin`, CSV, 설정 파일을 함께 보존하세요. 예전 `checkpoint.bin`도 자동으로 읽습니다. 복원 파일은 Python pickle 형식이므로 직접 생성한 신뢰할 수 있는 결과만 사용하세요.
- Windows에서 파일이 잠시 잠겨 있으면 자동 재시도합니다. 새 체크포인트를 저장한 뒤 이전 파일을 정리합니다. 잠겨서 남은 이전 파일은 다음 저장 때 다시 정리합니다. 여러 파일이 있어도 가장 최근에 저장이 완료된 스텝부터 이어집니다.
- 시나리오 목록, 입력 파일이나 정책 코드가 달라지면 이어쓰기를 중단합니다. 변경된 조건으로 실험하려면 `python -m experiment batch --run-id v2`처럼 별도 이름을 쓰고 재개할 때도 유지합니다.

| 명령 | 용도 |
| --- | --- |
| `python -m experiment batch --workers 1` | 메모리 사용량을 줄이려면 한 번에 한 기후씩 실행합니다. 병렬 실행과 같은 체크포인트를 사용합니다. |
| `python -m experiment batch --max-steps 12` | 이번에 전체 합계로 최대 12스텝을 추가 실행합니다. 남은 스텝을 기후 순서대로 할당하므로 한 기후에만 배정될 수 있습니다. |
| `python -m experiment batch --steps 12` | 각 시나리오의 처음 12스텝만 별도 실험 폴더에 평가합니다. 재개 및 조회에도 `--steps 12`를 붙입니다. |
| `python -m experiment batch --checkpoint-every 1` | 이전처럼 매 스텝마다 복원용 체크포인트를 저장합니다. |
| `python -m experiment analyze` | 완료된 시나리오를 기존 평가들과 함께 `analysis/comparison.csv`에 모읍니다. |

### 구역 온도 계산

한 스텝에서 정책 평가에 사용한 보상과 보상 세부 항목을 로그에도 사용합니다. 같은 온도 격자와 시뮬레이션 시각에 대한 구역 평균을 재사용하고, 격자가 교체되거나 시각이 바뀌면 다시 계산합니다. 스텝을 마치면 이 캐시를 비웁니다.

`batch`와 `evaluate`는 [Numba 가속 코드](experiment/zone_temperatures.py)를 자동 적용합니다. 건물마다 격자 위치를 한 번 계산하고, 현재 격자 온도를 구역별로 모은 뒤 기존 NumPy 평균 연산을 그대로 사용합니다. 첫 실행 때 컴파일 시간이 추가될 수 있습니다. 기존 체크포인트에서 재개해도 가속 코드가 적용됩니다. [기존 결과 대조 및 속도 측정](analysis/numba_check/README.md)에서 검증 범위를 확인할 수 있습니다.

## 단일 시나리오 예시

이미 만들어 둔 예시 건물에서 두 정책을 1스텝씩 실행하고 평가 기록을 한 표로 모읍니다.

```powershell
python -m experiment evaluate --scenario scenarios/examples/seed_100000/atlanta_1 --policies example all_off --steps 1
python -m experiment analyze
```

[비교표](analysis/comparison.csv)의 한 행은 한 번의 실행에서 한 정책을 평가한 결과입니다. 1스텝 실행은 경로와 입출력을 점검하는 용도입니다. 성능 비교에는 재실 및 비재실 시간이 포함되도록 평가 기간을 정하세요.

## 실험 순서

### 외기 온도에 따라 야간 제어를 완화하는 정책

[eco_pi](policies/eco_pi.py)는 학습 없이 구역별로 야간 허용 온도와 출근 전 복귀 시점을 결정합니다. 업무 시작 전후를 짧게 확인하려면 월요일 05:45부터 시작하는 난방 예시를 실행하세요.

```powershell
python -m experiment evaluate --scenario scenarios/examples/seed_100000/atlanta_1_recovery --policies eco_pi --steps 5
python -m experiment analyze
```

일반 시나리오에서도 `--policies eco_pi`로 실행합니다. 예를 들어 `--policies eco_pi example`은 같은 시나리오에서 두 정책을 각각 평가합니다. [판단 기준과 시험 결과](analysis/eco_pi_check/README.md)에 가정과 조정할 값을 정리했습니다.

### 1. 정책 작성

[policies/example.py](policies/example.py)를 `policies/my_policy.py`로 복사하고 `Policy.get_action(obs)`를 수정합니다. 예시는 대회 PID의 출력을 그대로 사용합니다. 새 정책은 `Policy(building_meta_data, action_spec)`로 생성하며, 매 스텝 `continuous_action`과 `discrete_action`을 담은 딕셔너리를 반환합니다. [공식 인터페이스 설명](neurips-2026-smart-buildings/smart_buildings/baselines/transfer_policy.py)을 참고하세요.

명령줄에는 파일명에서 `.py`를 뺀 이름을 씁니다. 공식 정책 `all_off`, `bang_bang`, `fixed_setpoint`, `pid`, `pid_water`, `transfer`도 선택할 수 있습니다. 같은 이름이면 로컬 파일을 우선합니다.

### 2. 시나리오 생성

[configs/scenario.yaml](configs/scenario.yaml)에 seed, 기후, 물성을 입력합니다. [시나리오 설정 안내](configs/README.md)에 연구 물성 적용 순서와 옵션을 정리했습니다.

```powershell
python make_scenario.py --list-seeds 100060 100070
python make_scenario.py --seed 100062 --weather atlanta_1
```

`python -m experiment scenario`도 같은 생성기를 실행합니다. 시나리오는 `scenarios/seed_100062/atlanta_1/`에 저장됩니다. 이미 생성했다면 해당 폴더를 그대로 평가할 수 있습니다.

### 3. 같은 시나리오에서 정책 평가

```powershell
python -m experiment evaluate --scenario scenarios/seed_100062/atlanta_1 --policies my_policy pid --steps 12
```

한 번에 한 시나리오와 여러 정책을 지정합니다. 기본 시간 간격은 5분으로 12스텝은 1시간입니다. `--steps`를 생략하면 1스텝만 실행합니다. 에피소드가 끝나면 먼저 종료합니다.

각 실행은 `results/<실행 시각>/<건물>/<기후>/`에 당시의 `config.yaml`, `config.gin`을 복사하고 정책별 하위 폴더를 만듭니다. 각 정책의 `summary.json`에 보상, 평균 온도, 소비 에너지, 온도 범위 이탈 시간을 저장합니다. [스텝별 로그 안내](analysis/README.md)에서 파일별 단위와 연결 방법을 확인하세요.

### 4. 결과 비교

```powershell
python -m experiment analyze
```

완료된 평가를 읽어 `analysis/comparison.csv`를 갱신합니다. 원본 로그는 유지됩니다. `run`으로 같은 실행을 찾고 `building`, `weather`, `total_steps`와 당시의 물성을 확인한 뒤 `avg_reward`, `total_reward`, 에너지 비용과 탄소 배출 지표를 비교하세요. 다른 이름으로 저장하려면 `--output analysis/trial_01.csv`를 추가합니다. 별도 분석 노트와 그래프는 `analysis/`에 보관합니다.

### 5. 한 스텝의 관측, 제어, 상태 변화, 보상 조회

아래 예시에서 `$run`을 평가 직후 출력된 폴더로 바꾸고 뒤에 정책 이름을 붙입니다. 첫 스텝은 0입니다.

```powershell
$run = "results/20261228_105939_378357/seed_100000/atlanta_1"
python -m experiment analyze --policy-dir "$run/example" --step 1
```

[한 스텝의 JSON 예시](analysis/20261228_105939_378357/example/step_1.json)에는 정책에 전달한 관측, 정책 행동, 장치 명령, 다음 관측, 구역별 변화와 보상이 함께 들어 있습니다. 전체 평가를 분석할 때는 [transitions.csv 예시](results/20261228_105939_378357/seed_100000/atlanta_1/example/transitions.csv)부터 확인하세요. 상세 기록 기능 추가 전에 수행한 평가에는 이 파일이 없습니다.

## 코드와 원본 데이터

| 위치 | 내용 |
| --- | --- |
| [experiment/](experiment/) | 시나리오 생성, 정책 평가, 결과 집계 코드 |
| [tests/](tests/) | 자동 테스트 |
| [raw/](raw/) | 원본 건물 Parquet와 마스크 |
| [neurips-2026-smart-buildings/](neurips-2026-smart-buildings/) | 대회 시뮬레이터, 기후 데이터, 공식 정책 |

```powershell
& ~/anaconda3/envs/sb-research/python.exe -m unittest discover -s tests -v
```
