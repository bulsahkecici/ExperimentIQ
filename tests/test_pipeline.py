from experimentiq.pipeline import analyze_experiment
from experimentiq.simulation.generator import generate_experiment


def test_pipeline_end_to_end():
    frame = generate_experiment(n_users=600, absolute_effect=0.04, scenario="positive", seed=11)
    result = analyze_experiment(
        frame,
        experiment={
            "name": "pipe",
            "primary_metric": "converted",
            "metric_type": "binary",
            "planned_sample_size": 600,
            "minimum_practical_effect": 0.01,
        },
    )
    assert result["n_units"] == 600
    assert "decision" in result
    assert result["analysis"]["frequentist"]["method"] == "two_proportion_ztest"
