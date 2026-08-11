"""Deterministic statistical calculations for validated analysis plans."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats

from .models import ContractModel

Number = float | int | np.floating | np.integer
NullableNumber = Number | None


class DescriptiveSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n: int
    missing: int
    mean: float | None
    standard_deviation: float | None
    median: float | None
    q1: float | None
    q3: float | None
    minimum: float | None
    maximum: float | None


class AnalysisResult(ContractModel):
    method: str
    status: Literal["complete", "descriptive_only", "blocked"] = "complete"
    reason_code: str | None = None
    n_a: int | None = None
    n_b: int | None = None
    n_pairs: int | None = None
    estimate: float | None = None
    ci_lower: float | None = None
    ci_upper: float | None = None
    statistic: float | None = None
    p_value: float | None = None
    effect_size_name: str | None = None
    effect_size: float | None = None
    auxiliary_effects: dict[str, float] = Field(default_factory=dict)
    descriptives: dict[str, DescriptiveSummary] = Field(default_factory=dict)
    analyzed_ids: list[str] = Field(default_factory=list)
    missing_handling: str
    confidence_level: float | None = None
    random_seed: int | None = None


def _clean(values: Sequence[NullableNumber] | np.ndarray) -> tuple[np.ndarray, list[int]]:
    cleaned: list[float] = []
    indices: list[int] = []
    for index, value in enumerate(values):
        if value is None:
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        cleaned.append(number)
        indices.append(index)
    return np.asarray(cleaned, dtype=float), indices


def descriptive_summary(values: Sequence[NullableNumber] | np.ndarray) -> DescriptiveSummary:
    cleaned, _ = _clean(values)
    missing = len(values) - len(cleaned)
    if len(cleaned) == 0:
        return DescriptiveSummary(
            n=0,
            missing=missing,
            mean=None,
            standard_deviation=None,
            median=None,
            q1=None,
            q3=None,
            minimum=None,
            maximum=None,
        )
    return DescriptiveSummary(
        n=len(cleaned),
        missing=missing,
        mean=float(np.mean(cleaned)),
        standard_deviation=float(np.std(cleaned, ddof=1)) if len(cleaned) > 1 else None,
        median=float(np.median(cleaned)),
        q1=float(np.quantile(cleaned, 0.25)),
        q3=float(np.quantile(cleaned, 0.75)),
        minimum=float(np.min(cleaned)),
        maximum=float(np.max(cleaned)),
    )


def _confidence_bounds(
    estimate: float, standard_error: float, degrees_freedom: float, confidence: float
) -> tuple[float, float]:
    critical = float(stats.t.ppf(1 - (1 - confidence) / 2, degrees_freedom))
    margin = critical * standard_error
    return estimate - margin, estimate + margin


def _independent_ids(indices_a: list[int], indices_b: list[int]) -> list[str]:
    return [*[f"a:{index}" for index in indices_a], *[f"b:{index}" for index in indices_b]]


def welch_two_group(
    group_a: Sequence[NullableNumber] | np.ndarray,
    group_b: Sequence[NullableNumber] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> AnalysisResult:
    """Welch mean comparison with Hedges g and analytical confidence interval."""

    a, indices_a = _clean(group_a)
    b, indices_b = _clean(group_b)
    if len(a) < 2 or len(b) < 2:
        return AnalysisResult(
            method="welch_t",
            status="blocked",
            reason_code="INSUFFICIENT_GROUP_SIZE",
            n_a=len(a),
            n_b=len(b),
            descriptives={
                "group_a": descriptive_summary(group_a),
                "group_b": descriptive_summary(group_b),
            },
            analyzed_ids=_independent_ids(indices_a, indices_b),
            missing_handling="independent_complete_cases",
            confidence_level=confidence,
        )

    mean_difference = float(np.mean(a) - np.mean(b))
    variance_a = float(np.var(a, ddof=1))
    variance_b = float(np.var(b, ddof=1))
    component_a = variance_a / len(a)
    component_b = variance_b / len(b)
    standard_error = math.sqrt(component_a + component_b)
    degrees_freedom = (component_a + component_b) ** 2 / (
        component_a**2 / (len(a) - 1) + component_b**2 / (len(b) - 1)
    )
    ci_lower, ci_upper = _confidence_bounds(
        mean_difference, standard_error, degrees_freedom, confidence
    )
    test = stats.ttest_ind(a, b, equal_var=False, nan_policy="omit")

    pooled_variance = (
        (len(a) - 1) * variance_a + (len(b) - 1) * variance_b
    ) / (len(a) + len(b) - 2)
    pooled_standard_deviation = math.sqrt(pooled_variance)
    correction = 1 - 3 / (4 * (len(a) + len(b) - 2) - 1)
    hedges_g = (
        correction * mean_difference / pooled_standard_deviation
        if pooled_standard_deviation > 0
        else None
    )
    return AnalysisResult(
        method="welch_t",
        n_a=len(a),
        n_b=len(b),
        estimate=mean_difference,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        statistic=float(test.statistic),
        p_value=float(test.pvalue),
        effect_size_name="hedges_g",
        effect_size=hedges_g,
        descriptives={
            "group_a": descriptive_summary(group_a),
            "group_b": descriptive_summary(group_b),
        },
        analyzed_ids=_independent_ids(indices_a, indices_b),
        missing_handling="independent_complete_cases",
        confidence_level=confidence,
    )


def _bootstrap_ci(
    estimator: Callable[[np.ndarray, np.ndarray], float],
    a: np.ndarray,
    b: np.ndarray,
    confidence: float,
    seed: int,
    *,
    paired: bool,
    resamples: int = 4000,
) -> tuple[float, float]:
    generator = np.random.default_rng(seed)
    estimates = np.empty(resamples, dtype=float)
    for index in range(resamples):
        if paired:
            sample_indices = generator.integers(0, len(a), size=len(a))
            estimates[index] = estimator(a[sample_indices], b[sample_indices])
        else:
            sample_a = a[generator.integers(0, len(a), size=len(a))]
            sample_b = b[generator.integers(0, len(b), size=len(b))]
            estimates[index] = estimator(sample_a, sample_b)
    alpha = 1 - confidence
    lower, upper = np.quantile(estimates, [alpha / 2, 1 - alpha / 2])
    return float(lower), float(upper)


def mann_whitney_two_group(
    group_a: Sequence[NullableNumber] | np.ndarray,
    group_b: Sequence[NullableNumber] | np.ndarray,
    *,
    confidence: float = 0.95,
    seed: int = 20260811,
) -> AnalysisResult:
    """Two-sided Mann-Whitney analysis with rank-biserial effect."""

    a, indices_a = _clean(group_a)
    b, indices_b = _clean(group_b)
    if len(a) == 0 or len(b) == 0:
        return AnalysisResult(
            method="mann_whitney",
            status="blocked",
            reason_code="EMPTY_GROUP",
            n_a=len(a),
            n_b=len(b),
            descriptives={
                "group_a": descriptive_summary(group_a),
                "group_b": descriptive_summary(group_b),
            },
            analyzed_ids=_independent_ids(indices_a, indices_b),
            missing_handling="independent_complete_cases",
            confidence_level=confidence,
            random_seed=seed,
        )
    test = stats.mannwhitneyu(a, b, alternative="two-sided", method="auto")
    probability = float(test.statistic) / (len(a) * len(b))
    rank_biserial = 2 * probability - 1

    def hodges_lehmann(left: np.ndarray, right: np.ndarray) -> float:
        return float(np.median(np.subtract.outer(left, right)))

    estimate = hodges_lehmann(a, b)
    ci_lower, ci_upper = _bootstrap_ci(
        hodges_lehmann, a, b, confidence, seed, paired=False
    )
    return AnalysisResult(
        method="mann_whitney",
        n_a=len(a),
        n_b=len(b),
        estimate=estimate,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        statistic=float(test.statistic),
        p_value=float(test.pvalue),
        effect_size_name="rank_biserial",
        effect_size=rank_biserial,
        auxiliary_effects={"probability_of_superiority": probability},
        descriptives={
            "group_a": descriptive_summary(group_a),
            "group_b": descriptive_summary(group_b),
        },
        analyzed_ids=_independent_ids(indices_a, indices_b),
        missing_handling="independent_complete_cases",
        confidence_level=confidence,
        random_seed=seed,
    )


def _complete_pairs(
    group_a: Sequence[NullableNumber] | np.ndarray,
    group_b: Sequence[NullableNumber] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    if len(group_a) != len(group_b):
        raise ValueError("paired groups must have equal input length")
    a_values: list[float] = []
    b_values: list[float] = []
    identifiers: list[str] = []
    for index, (left, right) in enumerate(zip(group_a, group_b, strict=True)):
        if left is None or right is None:
            continue
        left_value = float(left)
        right_value = float(right)
        if not math.isfinite(left_value) or not math.isfinite(right_value):
            continue
        a_values.append(left_value)
        b_values.append(right_value)
        identifiers.append(str(index))
    return np.asarray(a_values), np.asarray(b_values), identifiers


def paired_two_group(
    group_a: Sequence[NullableNumber] | np.ndarray,
    group_b: Sequence[NullableNumber] | np.ndarray,
    *,
    confidence: float = 0.95,
) -> AnalysisResult:
    """Paired t analysis that removes incomplete observations as whole pairs."""

    a, b, identifiers = _complete_pairs(group_a, group_b)
    if len(a) < 2:
        return AnalysisResult(
            method="paired_t",
            status="blocked",
            reason_code="INSUFFICIENT_COMPLETE_PAIRS",
            n_pairs=len(a),
            analyzed_ids=identifiers,
            missing_handling="complete_pairs",
            confidence_level=confidence,
        )
    differences = a - b
    estimate = float(np.mean(differences))
    standard_deviation = float(np.std(differences, ddof=1))
    standard_error = standard_deviation / math.sqrt(len(differences))
    ci_lower, ci_upper = _confidence_bounds(
        estimate, standard_error, len(differences) - 1, confidence
    )
    test = stats.ttest_rel(a, b, nan_policy="omit")
    effect = estimate / standard_deviation if standard_deviation > 0 else None
    return AnalysisResult(
        method="paired_t",
        n_pairs=len(a),
        estimate=estimate,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        statistic=float(test.statistic),
        p_value=float(test.pvalue),
        effect_size_name="standardized_mean_change",
        effect_size=effect,
        descriptives={"paired_differences": descriptive_summary(differences)},
        analyzed_ids=identifiers,
        missing_handling="complete_pairs",
        confidence_level=confidence,
    )


def wilcoxon_two_group(
    group_a: Sequence[NullableNumber] | np.ndarray,
    group_b: Sequence[NullableNumber] | np.ndarray,
    *,
    confidence: float = 0.95,
    seed: int = 20260811,
) -> AnalysisResult:
    """Wilcoxon signed-rank analysis with a deterministic paired bootstrap interval."""

    a, b, identifiers = _complete_pairs(group_a, group_b)
    if len(a) == 0:
        return AnalysisResult(
            method="wilcoxon",
            status="blocked",
            reason_code="NO_COMPLETE_PAIRS",
            n_pairs=0,
            analyzed_ids=[],
            missing_handling="complete_pairs",
            confidence_level=confidence,
            random_seed=seed,
        )
    differences = a - b
    if np.all(differences == 0):
        return AnalysisResult(
            method="wilcoxon",
            status="descriptive_only",
            reason_code="ALL_DIFFERENCES_ZERO",
            n_pairs=len(a),
            estimate=0.0,
            effect_size_name="rank_biserial",
            effect_size=0.0,
            analyzed_ids=identifiers,
            missing_handling="complete_pairs",
            confidence_level=confidence,
            random_seed=seed,
        )
    test = stats.wilcoxon(differences, alternative="two-sided", method="auto")
    nonzero = differences[differences != 0]
    ranks = stats.rankdata(np.abs(nonzero))
    positive = float(np.sum(ranks[nonzero > 0]))
    negative = float(np.sum(ranks[nonzero < 0]))
    rank_biserial = (positive - negative) / (positive + negative)

    def paired_median(left: np.ndarray, right: np.ndarray) -> float:
        return float(np.median(left - right))

    estimate = paired_median(a, b)
    ci_lower, ci_upper = _bootstrap_ci(
        paired_median, a, b, confidence, seed, paired=True
    )
    return AnalysisResult(
        method="wilcoxon",
        n_pairs=len(a),
        estimate=estimate,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        statistic=float(test.statistic),
        p_value=float(test.pvalue),
        effect_size_name="rank_biserial",
        effect_size=rank_biserial,
        descriptives={"paired_differences": descriptive_summary(differences)},
        analyzed_ids=identifiers,
        missing_handling="complete_pairs",
        confidence_level=confidence,
        random_seed=seed,
    )
