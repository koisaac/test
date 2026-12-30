# 건물 seed로 시나리오 만들기

[프로젝트 루트](../)에서 PowerShell을 열고 실행합니다. 현재 PC에서는 기본 Anaconda Python이 Parquet 파일을 읽고 `sb-research` 환경이 시뮬레이터를 실행합니다. `make_scenario.py`가 두 환경을 자동으로 연결합니다. 다른 PC에서는 NeurIPS 시뮬레이터와 PyArrow가 함께 설치된 환경에서도 실행할 수 있습니다.

## 1. 건물과 기후 선택

```powershell
python make_scenario.py --list-seeds 100060 100070
python make_scenario.py --list-weather
```

`raw`의 seed는 100000부터 104999까지입니다. 목록은 층수, 구역 수, 공조기 수, 최소 구역 면적(m²)을 보여 줍니다. 시뮬레이터가 허용하는 최소 구역 면적은 20 m²입니다. 전체 5,000개 중 3,541개가 원본의 면적 검사를 통과했습니다. 이 중 11개에는 수치 해석 실패 예측이 있어 생성 시 경고가 표시됩니다.

기후는 atlanta, denver, fairbanks, minneapolis, phoenix, singapore에 도시별 1~8번이 있습니다. 각 프리셋의 CSV, 시작 시각, 대류 열전달계수를 사용합니다. 기본 에피소드는 30일이고 한 스텝은 5분입니다.

## 2. 시나리오 생성

[scenario.yaml](scenario.yaml)에서 seed, weather, construction을 수정하고 원하는 물성 줄의 앞에 있는 `#`을 지운 뒤 값을 바꿉니다. 들여쓰기는 두 칸으로 유지합니다.

```yaml
seed: 101000
weather: [phoenix_5, fairbanks_1]
construction: heavy_masonry
materials:
  exterior_cv_conductivity: 0.17
  interior_wall_cv_density: 450
```

```powershell
python make_scenario.py
```

명령줄에서도 같은 설정을 지정할 수 있습니다. 명령줄에서 지정한 값이 YAML보다 우선합니다. 다른 YAML 파일을 쓰려면 `--config 파일명.yaml`을 붙입니다.

```powershell
python make_scenario.py --seed 101000 --weather phoenix_5 fairbanks_1 --construction heavy_masonry --set exterior_cv_conductivity=0.17 --set interior_wall_cv_density=450
```

물성 비교 실험은 `--output-dir`로 구분할 수 있습니다. 같은 폴더에 재생성하려면 `--overwrite`를 사용합니다.

```powershell
python make_scenario.py --seed 100000 --weather atlanta_1 --output-dir scenarios/baseline
python make_scenario.py --seed 100000 --weather atlanta_1 --output-dir scenarios/insulated --set exterior_cv_conductivity=0.17
```

### 물성 선택 기준

`--list-seeds`의 **연구 물성** 열에서 연구 표본 여부를 확인합니다. `thermal_selection.csv`의 119개 중 `raw`에 해당하는 113개 건물(`kind=default`)에 외벽 열전도율·밀도·비열, 내벽 열전도율·밀도, 실내 축열체 밀도를 자동 적용합니다.

각 항목은 **명령줄 `--set` > YAML `materials` > 연구 CSV > `construction` 프리셋** 순으로 결정됩니다. 표본에 없는 seed는 연구값 단계를 건너뜁니다. 기본 프리셋은 `medium_concrete`이고 `heavy_masonry`, `light_steel_frame`, `curtain_wall`도 지원합니다.

```powershell
python make_scenario.py --seed 100062 --weather atlanta_1 --output-dir scenarios/study
python make_scenario.py --seed 100062 --weather atlanta_1 --set exterior_cv_conductivity=0.17 --output-dir scenarios/custom
```

기본 YAML에서 위 두 명령을 실행하면 외벽 열전도율은 각각 0.3397과 0.17입니다. 외벽 밀도는 둘 다 연구값 589.2517 kg/m³입니다. 생성된 `config.yaml` 맨 위 주석에서 연구값과 직접 입력값이 적용된 항목을 구분할 수 있습니다.

기본 경로는 프로젝트 폴더 기준 `../Smart_Buildings_Round2_Complete_Research/experiments/Round2_Default_Study/data/thermal/thermal_selection.csv`입니다. 파일이 없으면 경고 후 프리셋과 직접 입력값을 사용합니다. 파일을 옮겼다면 `--thermal-csv "D:/data/thermal_selection.csv"`처럼 경로를 지정하세요. 직접 지정한 파일이 없으면 실행을 중단합니다.

| 적용 부위 | 물성 이름 앞부분 |
| --- | --- |
| 외벽 | `exterior_cv_` |
| 내벽 | `interior_wall_cv_` |
| 실내 공기 | `interior_cv_` |
| 실내 축열체 | `interior_mass_cv_` |

이름 뒤에 `conductivity`(열전도율, W/(m·K)), `density`(밀도, kg/m³), `heat_capacity`(비열, J/(kg·K))를 붙입니다. 양의 유한한 수만 받습니다. 열전도율에는 시뮬레이터 격자에서의 유효값을 입력합니다. 외벽 열관류율 U와 단위가 다릅니다.

## 3. 결과 확인

기본 출력 위치는 `scenarios/seed_<번호>/<기후>/`입니다. 원본 생성 조건으로 건물을 복원한 뒤 외곽 마스크와 평면도·구역 지도 해시, 구역별 면적을 대조합니다. 구역별 공조기 배정과 구역당 재실 인원은 원본을 따릅니다.

- `config.gin`으로 시뮬레이터를 실행합니다.
- `config.yaml`에서 실제로 적용된 물성 12개와 기후 설정을 확인합니다.
- `floor_plan.npy`와 `zone_map.npy`에 평면도와 구역 지도가 저장됩니다.

GIN은 한글 Windows 경로에서도 작업 폴더와 상관없이 실행하도록 절대 경로를 사용합니다. 프로젝트나 결과 폴더를 옮겼다면 새 위치에서 다시 생성하세요. 시뮬레이터의 자동 metrics 기록은 꺼져 있습니다.

아래 명령은 함께 제공한 예시를 1스텝 실행합니다. 생성한 시나리오를 실행할 때는 `--config` 뒤의 경로를 교체하세요.

```powershell
& ~/anaconda3/envs/sb-research/python.exe neurips-2026-smart-buildings/smart_buildings/run_environment.py --config scenarios/examples/seed_100000/atlanta_1/config.gin --steps 1
```

자동 테스트는 다음 명령으로 실행합니다.

```powershell
& ~/anaconda3/envs/sb-research/python.exe -m unittest discover -s tests -v
```
