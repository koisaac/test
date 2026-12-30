# 다른 실험에서 건물 시뮬레이터 사용하기

정책을 바꿔 비교할 때는 `policies/`에 정책만 추가하고 기존 평가기를 사용하면 된다. 학습 알고리즘에 연결하거나 스텝마다 별도 지표를 계산하려면 [실행 가능한 예제](simulation_example.py)의 `simulate()`부터 읽는 것이 좋다.

| 실험 목적 | 사용할 코드 | 결과 |
| --- | --- | --- |
| 정책의 입력과 출력을 직접 확인 | [simulation_example.py](simulation_example.py) | Python에서 한 스텝씩 반환. 파일 저장 없음 |
| 같은 건물과 기후에서 정책 여러 개 비교 | [evaluate.py](experiment/evaluate.py)의 `run_one()` | 정책별 상세 CSV와 요약. 매번 새 실행 폴더 생성 |
| 여러 기후 장기 평가, 병렬 실행과 재개 | [batch.py](experiment/batch.py)의 `run_batch()` | 기후별 CSV, 요약, 복원 파일 |
| 이미 끝난 실험에서 특정 스텝 조회 | [analyze.py](experiment/analyze.py)의 `load_step()` | 시뮬레이션을 다시 돌리지 않고 전후 상태와 행동 조회 |

## 1. 5스텝으로 흐름 익히기

이 PC에서는 프로젝트 최상위 폴더의 PowerShell에서 아래 명령으로 실행한다. 예시는 월요일 05시 45분에 시작해 5분씩 5스텝 진행한다.

```powershell
& ~/anaconda3/envs/sb-research/python.exe simulation_example.py
```

예제의 핵심은 아래 순서다. `prepare_environment`는 시나리오의 `config.gin`으로 환경을 만들고 구역과 설비의 연결, 정책 입출력 정보, 시작 시각, 업무일 일정을 준비한다. `policy_class("eco_pi")`는 [policies/eco_pi.py](policies/eco_pi.py)의 `Policy` 클래스를 찾는다.

```python
from experiment import ROOT
from experiment.evaluate import official, policy_class, prepare_environment

folder = ROOT / "scenarios/seed_100425/atlanta_1"
env, metadata = prepare_environment(folder)
spec = env.action_spec()
policy = policy_class("eco_pi")(metadata, spec)
obs, _ = env.reset()

for step in range(12):
    raw = official.get_policy_action(policy, obs)
    action = official.validate_action(raw, spec)
    next_obs, reward, terminated, truncated, info = env.step(action)
    print(step, reward)
    if terminated or truncated:
        break
    obs = next_obs
```

- `env.reset()`으로 초기 관측을 받는다. 정책은 시나리오 시작 때 한 번 만든다. 매 스텝 다시 만들면 PI 적분값과 외기 온도 이력 등이 사라진다.
- `obs`는 현재 정책 입력이다. 인덱스의 의미는 `metadata["observation_field_names"]`에서 확인한다. 구역 온도처럼 정규화된 값은 `observation_normalization_metadata`의 표준편차와 평균으로 원래 단위를 복원한다. 외기 센서처럼 이미 K 단위인 항목도 있다.
- `validate_action()`은 연속 행동을 `float32`, 이산 행동을 `int32`로 변환하고 배열 크기를 검사한다. 값의 범위는 정책에서 확인한다. 건물마다 설비 수가 달라지므로 `spec`에서 크기를 가져온다.
- `env.step(action)`을 한 번 호출하면 설비 명령 적용, 건물 열전달과 대류 계산, 다음 관측과 보상 계산이 진행된다. 종료 신호 중 하나가 참이면 멈춘다. 이 환경에서 `info`는 빈 딕셔너리이므로 세부 에너지와 구역별 위반 시간은 기존 평가기를 통해 기록한다.
- `obs = next_obs`로 다음 판단에 사용할 입력을 갱신한다. 학습용 전이 데이터는 이 대입 전에 `(obs, action, reward, next_obs, terminated, truncated)`를 저장한다.

## 2. 정책을 바꾸는 위치

[eco_pi.py](policies/eco_pi.py)의 `get_action()`은 `_schedule()`로 업무 여부와 출근까지 남은 시간을 구하고, `_demand()`로 구역별 제어량을 정한 뒤 `_actuate()`로 장치 명령을 만든다. 야간 허용 온도만 비교하려면 정책 파일을 새 이름으로 복사하고 `plan_setback()`을 바꾸면 된다.

```powershell
Copy-Item policies/eco_pi.py policies/eco_trial.py
# eco_trial.py에서 비교할 조건을 바꾼 뒤 같은 336스텝을 평가한다.
python -m experiment evaluate --scenario scenarios/seed_100425/atlanta_1 --policies eco_pi eco_trial --steps 336
```

새 파일은 `Policy(building_meta_data, action_spec)` 생성자와 `get_action(self, obs)`를 제공한다. 행동은 `continuous_action`과 `discrete_action` 배열을 담은 딕셔너리다. 연속 행동은 현재 시나리오에서 보통 −1부터 1까지의 정규화된 값이고, 운전 스위치는 0 또는 1이다. 장치별 실제 단위는 `native_actions.csv`에서 확인한다.

| 필요한 정보 | 메타데이터 키 |
| --- | --- |
| 구역 온도 센서 위치 | `zone_temp_indices`, `observation_field_names` |
| 댐퍼와 재열 밸브의 행동 위치 | `zone_action_indices` |
| 공조기와 담당 구역 | `ahu_zone_assignments` |
| 업무 시간, 목표 온도, 비업무일 | `morning_start_hour`, `evening_start_hour`, `comfort_temp_window`, `eco_temp_window`, `non_work_dates` |
| 시작 시각과 한 스텝의 초 단위 길이 | `start_timestamp`, `time_step_sec` |

정책 판단 근거를 분석하려면 매 스텝 같은 키를 가진 `self.diagnostics` 딕셔너리를 설정한다. 예를 들어 `self.diagnostics = dict(mode=period, hours_to_work=hours)`처럼 작성하면 평가기가 `decisions.csv`에 저장한다. 배치에서 정책 상태도 저장하므로 열린 파일과 같은 직렬화하기 어려운 객체를 정책 속성으로 두지 않는다.

## 3. 새 정책을 장기 평가하기

```powershell
python -m experiment batch --seed 100425 --policy eco_trial --run-id trial01
python -m experiment batch --seed 100425 --policy eco_trial --run-id trial01 --status
python -m experiment analyze
```

첫 명령과 같은 명령으로 재개한다. 기본적으로 같은 기간의 기후 2개를 함께 실행하며, 모든 기후가 끝나야 다음 기간으로 넘어간다. `--steps 12`는 기후마다 처음 12스텝만 별도 평가한다. `--max-steps 12`는 원래 평가 길이를 유지하면서 이번 실행에서 합계 12스텝까지만 추가한다.

장기 평가에서는 [trajectory.py](experiment/trajectory.py)의 `TrajectoryTracker.step(action)`이 내부에서 환경을 한 번 진행하고 상세 로그를 작성한다. 같은 스텝에서 `env.step()`을 추가 호출하면 시간이 두 번 진행된다. [checkpoint.py](experiment/checkpoint.py)와 [snapshot_files.py](experiment/snapshot_files.py)는 기본 12스텝마다 건물, 설비, 재실, 정책과 난수 상태를 저장한다. 초기화한 환경에 복원한 다음 다시 `reset()`을 호출하면 복원 상태가 지워진다.

## 4. 다른 건물이나 물성 실험에 연결하기

새 물성을 적용할 때는 출력 폴더를 분리한다. 예를 들어 외벽 열전도율만 바꾸는 두 기후 실험은 다음처럼 준비한다.

```powershell
python -m experiment scenario --seed 100425 --weather atlanta_1 denver_1 --set exterior_cv_conductivity=0.17 --output-dir scenarios/wall_trial
python -m experiment evaluate --scenario scenarios/wall_trial/seed_100425/atlanta_1 --policies eco_pi --steps 12
```

물성은 항목별로 명령줄 `--set`, YAML의 `materials`, 연구 CSV, 건축 프리셋 순으로 우선한다. [생성 설정](configs/README.md)을 참고한다. 이미 생성한 환경은 `config.gin`을 읽으므로 YAML만 고쳐서는 시뮬레이터에 물성이 바뀌지 않는다.

기본 `batch --seed`는 `scenarios/seed_<번호>`를 찾는다. 위처럼 별도 폴더를 사용한다면 다음 코드를 프로젝트 최상위에 `run_wall.py`로 저장하고 `sb-research` Python으로 실행한다. Windows 병렬 실행을 위해 시작 코드는 `if __name__ == "__main__"` 안에 둔다.

```python
from experiment import ROOT, batch
from experiment.evaluate import policy_class

if __name__ == "__main__":
    source = ROOT / "scenarios/wall_trial/seed_100425"
    output = ROOT / "results/batch_wall_trial" / source.name
    name = "eco_pi"
    targets = batch.scenarios(source, steps=12)  # 전체 기간은 steps 생략
    batch.run_batch(output, targets, name, policy_class(name), workers=2)
```

실험 길이나 입력을 바꾸면 `output`도 새 이름으로 지정한다. `results/<실험명>/<건물>/<기후>/<정책>/summary.json` 구조를 유지하면 기존 분석기가 발견한다.

## 5. 다른 프로젝트로 가져갈 때

- 같은 PC에서 별도 프로젝트를 쓴다면 원래 프로젝트 최상위 폴더를 Python 모듈 경로에 추가하면 된다. 새 PowerShell 창에서 아래처럼 설정하고 `sb-research` Python으로 실행한다.

```powershell
$env:PYTHONPATH = "C:\Users\hp\Desktop\간단한 정책 실험;$env:PYTHONPATH"
& ~/anaconda3/envs/sb-research/python.exe -c "from experiment import ROOT; print(ROOT)"
```

- 기존 시나리오 실행에는 `experiment/`, 사용할 `policies/`, 로컬 `neurips-2026-smart-buildings/smart_buildings/`와 기후 CSV, 시나리오별 `config.gin`, `config.yaml`, `floor_plan.npy`, `zone_map.npy`가 필요하다. `simulation_example.py`를 직접 가져다 쓸 때는 해당 파일도 포함한다.
- 새 시나리오 생성에는 `raw/`, `configs/`, PyArrow가 추가로 필요하다. 연구 물성을 재현하려면 `--thermal-csv`로 `thermal_selection.csv` 경로를 지정할 수 있다. 기존 시나리오만 실행한다면 이 생성용 데이터를 다시 읽지 않는다.
- 새 PC나 폴더에 복사하면 `config.gin`의 `floor_plan_filepath`, `zone_map_filepath`, `weather_csv_path`가 원래 절대 경로를 가리킬 수 있다. 새 위치에서 재생성하거나 세 경로를 확인한다. `ROOT`는 `experiment/`의 상위 폴더다. 모듈 경로만 추가하면 기본 결과는 원래 프로젝트에 저장된다.
- [환경의 step](neurips-2026-smart-buildings/smart_buildings/smart_control/environment/environment.py), [설비와 건물의 시간 진행](neurips-2026-smart-buildings/smart_buildings/smart_control/simulator/simulator_flexible_floor_plan.py), [열전달 방정식](neurips-2026-smart-buildings/smart_buildings/smart_control/simulator/finite_difference_solver.py)은 로컬 시뮬레이터에 있다. 평가기와 복원 코드가 내부 상태를 참조하므로 다른 버전으로 옮기면 짧은 시나리오에서 먼저 비교한다.

## 6. 저장된 한 스텝을 분석하기

```python
from experiment import ROOT
from experiment.analyze import load_step

folder = ROOT / "results/batch_seed_100425_eco_pi/seed_100425/atlanta_1/eco_pi"
record = load_step(folder, 0)
print(record["transition"]["reward"])
print(record["transition"]["total_energy_kwh"])
print(record["zones"][0]["delta_temp_k"])
```

`step=0`은 첫 제어다. 초기 관측을 받아 첫 행동을 적용하면 다음 관측과 해당 행동의 보상을 얻는다. N스텝에서 관측은 N+1개다. 정책 비교에는 같은 건물, 기후, 시작 시각과 길이를 사용하고 누적 보상, 총 에너지, 재실 중 온도 위반 시간을 함께 본다. [로그별 단위와 연결 방법](analysis/README.md)에서 상세 필드를 확인한다.
