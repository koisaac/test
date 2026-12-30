"""한 시나리오에서 정책을 실행하는 예시. 결과 파일을 만들지 않습니다."""

from pathlib import Path

from experiment import ROOT
from experiment.evaluate import official, policy_class, prepare_environment


def simulate(folder, policy_name="eco_pi", steps=5):
    """스텝마다 제어 전 관측, 행동, 보상, 제어 후 관측을 순서대로 반환합니다."""
    folder = Path(folder).resolve()
    policy_type = policy_class(policy_name)
    env, metadata = prepare_environment(folder)
    if not 1 <= steps <= int(env.steps_per_episode):
        raise ValueError(f"steps는 1~{int(env.steps_per_episode)} 사이로 지정하세요.")

    # 건물마다 구역과 장치 수가 다르므로 환경에서 행동 규격을 가져옵니다.
    spec = env.action_spec()
    policy = policy_type(metadata, spec)
    obs, _ = env.reset()

    for step in range(steps):
        # 이 시점의 관측만 사용해 행동을 결정하고 배열 크기와 자료형을 확인합니다.
        raw = official.get_policy_action(policy, obs)
        action = official.validate_action(raw, spec)
        next_obs, reward, terminated, truncated, _ = env.step(action)

        # 분석 코드가 배열을 수정해도 다음 스텝에 영향이 없도록 복사합니다.
        yield {
            "step": step,
            "observation": obs.copy(),
            "action": {name: values.copy() for name, values in action.items()},
            "reward": float(reward),
            "next_observation": next_obs.copy(),
            "terminated": bool(terminated),
            "truncated": bool(truncated),
        }
        if terminated or truncated:
            break
        obs = next_obs


if __name__ == "__main__":
    scenario = ROOT / "scenarios/examples/seed_100000/atlanta_1_recovery"
    total = 0.0
    for record in simulate(scenario, policy_name="eco_pi", steps=5):
        total += record["reward"]
        print(f"step={record['step']}  reward={record['reward']:.6f}")
    print(f"누적 보상 {total:.6f}")
