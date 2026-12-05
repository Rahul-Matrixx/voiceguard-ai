from benchmarks.benchmark import CASES, metrics


def test_synthetic_benchmark_has_positive_and_negative_labels():
    assert any(label for label, _ in CASES)
    assert any(not label for label, _ in CASES)


def test_benchmark_precision_recall_and_f1():
    result = metrics([True, True, False], [True, False, True])
    assert result == {"precision": 0.5, "recall": 0.5, "f1": 0.5}
