from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "eval"))
from speed_replay import average_kmh, error_stats, paired_speeds
from vbtracer import court


def test_endpoint_speed_uses_the_fitted_displacement_and_duration():
    fit = court.Flight3D(np.array([0.0, 3.0, 0.0]), np.array([3.0, 8.0, 1.0]), 1, 0.5, 20)
    duration = 1.2
    displacement = court.simulate(fit.p0, fit.v0, [0, duration])[-1] - fit.p0
    assert average_kmh(fit, duration) == pytest.approx(np.linalg.norm(displacement) / duration * 3.6)
    assert average_kmh(fit, duration) != pytest.approx(fit.speed * 3.6)
    with pytest.raises(ValueError, match="positive"):
        average_kmh(fit, 0)


def test_speed_methods_use_the_same_one_to_one_sample():
    events = [{"flight": 1.04, "kmh": 46, "average_kmh": 40}]
    truth = [{"t": 1.0}, {"t": 1.06}]
    assert list(paired_speeds(truth, events)) == [(truth[0], events[0]), (truth[1], None)]
    assert error_stats([-3, 1]) == "2.00% | 3.00% | 2.00 pp"
