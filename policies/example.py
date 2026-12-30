"""Copy this file and edit get_action to experiment with the built-in PID."""

from smart_buildings.baselines.pid import PIDPolicy


class Policy(PIDPolicy):
    def get_action(self, obs):
        action = super().get_action(obs)
        # 여기에서 continuous_action 또는 discrete_action을 조정합니다.
        return action
