# 한 스텝의 의사결정 추적

정책별 결과 폴더는 `results/<실행 시각>/<건물>/<기후>/<정책>/`입니다. 각 폴더에서 `step`은 0부터 시작합니다. 여러 실행의 파일을 연결할 때는 실행 시각, 건물, 기후, 정책도 키에 포함하세요.

## 데이터 연결

스텝 `t`에서 정책은 관측 `obs_id=t`를 받아 행동을 결정합니다. 시뮬레이터가 이 행동을 적용한 뒤 관측 `next_obs_id=t+1`과 보상을 반환합니다. N스텝을 실행하면 행동과 보상은 N개, 관측은 초기값을 포함해 N+1개입니다. 다음 행이 없는 마지막 스텝도 다음 관측을 조회할 수 있습니다.

| 파일 | 한 행의 단위 | 내용 |
| --- | --- | --- |
| `transitions.csv` | step | 전후 관측 ID, 전후 시각과 평균 온도, 온도 변화량, 보상과 구성 항목, 재실, 전기·가스 사용량, 온도 위반, 명령 수락·종료 여부 |
| `observations.csv` | obs_id | 정책에 전달한 관측 벡터의 모든 원소와 관측 시각 |
| `actions.csv` | step | 환경에 전달한 연속 행동, 이산 행동의 전체 값 |
| `decisions.csv` | step | `eco_pi`의 운전 모드, 다음 업무까지 남은 시간, 외기 온도, 구역 평균 허용 범위, 복귀 중인 구역 수, 최대 요구 강도 |
| `native_actions.csv` | step | 시뮬레이터가 변환한 장치별 명령값. 온도는 K, 압력은 Pa, 밸브·댐퍼는 비율 |
| `zones.csv` | step, zone | 제어 전후 평균 온도와 변화량, 보상 계산 온도, 난방·냉방 기준 온도, 재실 인원, 풍량, 온도 위반 |
| `vavs.csv` | step, vav | 연결된 구역과 AHU, 댐퍼·재열 밸브 명령 및 실제 전후 개도율, 풍량 |
| `ahus.csv` | step, ahu | 운전 여부, 공급 온도 설정값, 유효 정압 설정값, 재순환 비율, 풍량의 전후 상태 |
| `zone_summary.csv` | zone | 해당 구역의 누적 온도 위반 지표 |
| `timeseries.csv`, `reward_components.csv`, `ahu_log.csv` | step | 기존 공식 추적기의 센서 시계열, 보상 세부 내역, 공조기 로그 |
| `summary.json` | 정책 실행 | 실행 전체의 보상, 시간, 에너지와 온도 위반 합계 |

`manifest.json`에 관측·연속 행동·이산 행동의 벡터 순서, 정규화 계수, 장치별 구역 연결, 기존 CSV의 장치 순서가 있습니다. 예를 들어 `timeseries.csv`의 `zone_1_temp`는 VAV 배열의 두 번째 센서입니다. 실제 방 이름은 `timeseries_vav_order`와 `vav_zones`로 찾습니다. 물리적인 구역 온도 변화는 `zones.csv`의 `room_1` 같은 구역 ID를 사용하세요.

`policy_source/`에는 정책 클래스와 그 부모 클래스를 정의한 Python 파일을 복사합니다. 별도로 불러온 모델 가중치, 외부 라이브러리 환경이나 임의의 보조 파일은 포함되지 않습니다.

## 한 스텝을 Python으로 읽기

프로젝트 루트에서 다음과 같이 조회합니다. 상세 로그는 행 순서대로 읽으며 요청한 스텝만 반환합니다.

```python
from experiment.analyze import load_step

folder = "results/20261228_105939_378357/seed_100000/atlanta_1/example"
record = load_step(folder, 1)
print(record["observation"])
print(record["action"]["continuous_action"])
print(record["action"]["discrete_action"])
print(record["native_action"])
print(record["zones"][0])
print(record["vavs"][0])
print(record["ahus"][0])
print(record["transition"]["reward"])
print(record["next_observation"])
```

## 여러 스텝을 한 표로 읽기

```python
from pathlib import Path
import pandas as pd

folder = Path("results/20261228_105939_378357/seed_100000/atlanta_1/example")
steps = pd.read_csv(folder / "transitions.csv")
obs = pd.read_csv(folder / "observations.csv").set_index("obs_id")
actions = pd.read_csv(folder / "actions.csv").set_index("step")

trajectory = (
    steps.join(obs.add_prefix("obs."), on="obs_id", validate="many_to_one")
    .join(actions.add_prefix("action."), on="step", validate="one_to_one")
    .join(obs.add_prefix("next_obs."), on="next_obs_id", validate="many_to_one")
)
zones = pd.read_csv(folder / "zones.csv")
room = trajectory.merge(zones.query("zone == 'room_1'"), on="step", validate="one_to_one")
print(room[["step", "temp_before_k", "temp_after_k", "delta_temp_k", "reward"]])
```

같은 스텝의 구역 수만큼 보상이 중복되는 것을 피하려면 전체 에너지와 보상은 `transitions.csv`에서 합산하세요.

## 지표 해석

- `transitions.csv`의 `policy_ms`와 `summary.json`의 `avg_policy_ms`는 정책 호출 시간(ms)과 평균입니다. `seconds_per_step`은 환경을 한 스텝 진행하고 로그를 기록하는 시간(초)입니다. `decisions.csv`를 제공하는 정책은 `load_step`의 `decision`에서도 해당 스텝 판단을 볼 수 있습니다.

- `timestamp_before`와 `timestamp_after`는 실제 시뮬레이션 전후 시각입니다. 공식 환경은 한 스텝 진행한 후 그 시각부터 다음 구간의 재실과 보상을 계산합니다. `reward_start_utc`와 `reward_end_utc`는 해당 보상 메시지의 시각입니다. 시각을 임의로 이동하지 않고 `step`과 관측 ID로 연결합니다.
- `reward`는 해당 행동에 대해 환경이 반환한 값이고 `agent_reward`는 보상 함수 계산값입니다. 행동이 거부된 경우 두 값이 달라질 수 있습니다. `terminated`, `truncated`는 환경 종료 신호입니다. 사용자가 지정한 스텝 수에 도달하면 두 값이 모두 거짓이어도 평가가 끝납니다.
- 건물 상태는 구역과 설비 단위로 기록합니다. 구역 온도는 K, 온도 변화는 K 단위이며 섭씨 변화량과 같습니다. 전후 평균은 구역별 온도의 산술평균입니다. 실제 장치 개도율은 0~1, 풍량은 m³/s입니다. 명령과 적용값은 최소 개도율이나 정압 제한으로 달라질 수 있습니다.
- `electricity_kwh`와 `natural_gas_kwh`는 공식 보상 계산에 쓰인 전력·가스 소비율(W)에 구간 초를 곱해 3,600,000으로 나눈 시뮬레이션 소비량입니다. 전력에는 송풍기, 냉방, 펌프와 해당 시 전기 난방이 포함됩니다. `total_energy_kwh`는 두 소비량의 합입니다.
- 구역별 보상 계산 온도가 난방 기준 미만 또는 냉방 기준 초과이면 그 구간 전체를 위반으로 집계합니다. 5분 간격이면 5분 단위의 추정치입니다. `occupied_violation_minutes`는 재실 인원이 양수인 위반 시간, `violation_person_minutes`는 인원 × 위반 시간, `violation_degree_minutes`는 기준에서 벗어난 온도 차 × 시간입니다. `violation_zone_minutes`는 모든 구역의 위반 시간을 합산하므로 두 구역이 동시에 5분간 위반하면 10구역·분입니다.
