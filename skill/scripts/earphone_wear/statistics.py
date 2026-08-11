"""Deterministic statistical calculations for validated analysis plans."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Literal

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter  # type: ignore[import-untyped]
from lifelines.statistics import logrank_test  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats
from statsmodels.formula.api import mixedlm  # type: ignore[import-untyped]
from statsmodels.stats.contingency_tables import mcnemar  # type: ignore[import-untyped]
from statsmodels.stats.multitest import multipletests  # type: ignore[import-untyped]
from statsmodels.stats.oneway import (  # type: ignore[import-untyped]
    anova_oneway,
    effectsize_oneway,
)

from .models import AnalysisSpec, ContractModel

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
    contrast: str | None = None
    family_id: str | None = None
    adjusted_p_value: float | None = None
    adjustment_method: str | None = None
    post_hoc: list[AnalysisResult] = Field(default_factory=list)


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


def adjust_pvalues(
    p_values: Sequence[float],
    *,
    method: Literal["holm", "bonferroni", "fdr_bh"] = "holm",
) -> list[float]:
    """Apply a declared family-wise or false-discovery correction."""

    if not p_values:
        return []
    adjusted = multipletests(np.asarray(p_values, dtype=float), method=method)[1]
    return [float(value) for value in adjusted]


def _blocked(method: str, reason_code: str, missing_handling: str) -> AnalysisResult:
    return AnalysisResult(
        method=method,
        status="blocked",
        reason_code=reason_code,
        missing_handling=missing_handling,
    )


def _copy_metadata(result: AnalysisResult, spec: AnalysisSpec) -> AnalysisResult:
    return result.model_copy(
        update={
            "family_id": spec.family_id,
        }
    )


def _grouped_values(
    spec: AnalysisSpec, data: pd.DataFrame
) -> tuple[dict[str, np.ndarray], pd.DataFrame] | AnalysisResult:
    if spec.group_field not in data.columns:
        return _blocked(spec.method, "GROUP_FIELD_MISSING", "not_started")
    working = data.copy()
    if spec.outcome in working.columns:
        value_field = spec.outcome
    else:
        if "metric_id" in working.columns:
            working = working.loc[working["metric_id"].astype("string").eq(spec.outcome)]
        value_field = spec.value_field
    if value_field not in working.columns:
        return _blocked(spec.method, "OUTCOME_FIELD_MISSING", "not_started")
    working = working.assign(
        _analysis_value=pd.to_numeric(working[value_field], errors="coerce"),
        _analysis_group=working[spec.group_field].astype("string"),
    ).dropna(subset=["_analysis_value", "_analysis_group"])
    groups = {
        str(group_id): group["_analysis_value"].to_numpy(dtype=float)
        for group_id, group in working.groupby("_analysis_group", sort=True)
    }
    return groups, working


def _hedges_g_from_arrays(a: np.ndarray, b: np.ndarray) -> float | None:
    if len(a) < 2 or len(b) < 2:
        return None
    variance_a = float(np.var(a, ddof=1))
    variance_b = float(np.var(b, ddof=1))
    pooled_variance = (
        (len(a) - 1) * variance_a + (len(b) - 1) * variance_b
    ) / (len(a) + len(b) - 2)
    if pooled_variance <= 0:
        return None
    correction = 1 - 3 / (4 * (len(a) + len(b) - 2) - 1)
    return correction * float(np.mean(a) - np.mean(b)) / math.sqrt(pooled_variance)


def _games_howell(
    groups: dict[str, np.ndarray], confidence: float, family_id: str | None
) -> list[AnalysisResult]:
    names = sorted(groups)
    rows: list[AnalysisResult] = []
    for left_index, left_name in enumerate(names):
        for right_name in names[left_index + 1 :]:
            left = groups[left_name]
            right = groups[right_name]
            if len(left) < 2 or len(right) < 2:
                rows.append(
                    AnalysisResult(
                        method="games_howell",
                        status="blocked",
                        reason_code="INSUFFICIENT_GROUP_SIZE",
                        n_a=len(left),
                        n_b=len(right),
                        contrast=f"{left_name} - {right_name}",
                        family_id=family_id,
                        adjustment_method="games_howell",
                        missing_handling="independent_complete_cases",
                        confidence_level=confidence,
                    )
                )
                continue
            difference = float(np.mean(left) - np.mean(right))
            component_left = float(np.var(left, ddof=1)) / len(left)
            component_right = float(np.var(right, ddof=1)) / len(right)
            standard_error = math.sqrt(component_left + component_right)
            degrees_freedom = (component_left + component_right) ** 2 / (
                component_left**2 / (len(left) - 1)
                + component_right**2 / (len(right) - 1)
            )
            q_statistic = math.sqrt(2) * abs(difference) / standard_error
            p_value = float(
                stats.studentized_range.sf(q_statistic, len(groups), degrees_freedom)
            )
            q_critical = float(
                stats.studentized_range.ppf(confidence, len(groups), degrees_freedom)
            )
            margin = q_critical / math.sqrt(2) * standard_error
            rows.append(
                AnalysisResult(
                    method="games_howell",
                    n_a=len(left),
                    n_b=len(right),
                    estimate=difference,
                    ci_lower=difference - margin,
                    ci_upper=difference + margin,
                    statistic=q_statistic,
                    p_value=p_value,
                    effect_size_name="hedges_g",
                    effect_size=_hedges_g_from_arrays(left, right),
                    contrast=f"{left_name} - {right_name}",
                    family_id=family_id,
                    adjusted_p_value=p_value,
                    adjustment_method="games_howell",
                    missing_handling="independent_complete_cases",
                    confidence_level=confidence,
                )
            )
    return rows


def _run_welch_anova(spec: AnalysisSpec, groups: dict[str, np.ndarray]) -> AnalysisResult:
    usable = {name: values for name, values in groups.items() if len(values) >= 2}
    if len(usable) < 3:
        return _blocked(spec.method, "INSUFFICIENT_GROUPS", "independent_complete_cases")
    samples = list(usable.values())
    result = anova_oneway(samples, use_var="unequal", welch_correction=True)
    means = np.asarray([np.mean(values) for values in samples], dtype=float)
    variances = np.asarray([np.var(values, ddof=1) for values in samples], dtype=float)
    sizes = np.asarray([len(values) for values in samples], dtype=float)
    f_squared = float(effectsize_oneway(means, variances, sizes, use_var="unequal"))
    return AnalysisResult(
        method="welch_anova",
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        effect_size_name=spec.effect_size,
        effect_size=f_squared,
        family_id=spec.family_id,
        post_hoc=_games_howell(
            usable, spec.confidence_level or 0.95, spec.family_id or spec.analysis_id
        ),
        missing_handling="independent_complete_cases",
        confidence_level=spec.confidence_level,
    )


def _holm_pairwise_mann_whitney(
    groups: dict[str, np.ndarray], family_id: str | None
) -> list[AnalysisResult]:
    names = sorted(groups)
    rows: list[AnalysisResult] = []
    raw_p_values: list[float] = []
    for left_index, left_name in enumerate(names):
        for right_name in names[left_index + 1 :]:
            left = groups[left_name]
            right = groups[right_name]
            test = stats.mannwhitneyu(left, right, alternative="two-sided", method="auto")
            probability = float(test.statistic) / (len(left) * len(right))
            raw_p_values.append(float(test.pvalue))
            rows.append(
                AnalysisResult(
                    method="mann_whitney_post_hoc",
                    n_a=len(left),
                    n_b=len(right),
                    estimate=float(np.median(np.subtract.outer(left, right))),
                    statistic=float(test.statistic),
                    p_value=float(test.pvalue),
                    effect_size_name="rank_biserial",
                    effect_size=2 * probability - 1,
                    contrast=f"{left_name} - {right_name}",
                    family_id=family_id,
                    adjustment_method="holm",
                    missing_handling="independent_complete_cases",
                )
            )
    adjusted = adjust_pvalues(raw_p_values, method="holm")
    return [row.model_copy(update={"adjusted_p_value": value}) for row, value in zip(rows, adjusted)]


def _run_kruskal_wallis(spec: AnalysisSpec, groups: dict[str, np.ndarray]) -> AnalysisResult:
    usable = {name: values for name, values in groups.items() if len(values) > 0}
    if len(usable) < 3:
        return _blocked(spec.method, "INSUFFICIENT_GROUPS", "independent_complete_cases")
    result = stats.kruskal(*usable.values(), nan_policy="omit")
    total_n = sum(len(values) for values in usable.values())
    epsilon_squared = max(
        0.0, (float(result.statistic) - len(usable) + 1) / (total_n - len(usable))
    )
    family_id = spec.family_id or spec.analysis_id
    return AnalysisResult(
        method="kruskal_wallis",
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        effect_size_name=spec.effect_size,
        effect_size=epsilon_squared,
        family_id=family_id,
        post_hoc=_holm_pairwise_mann_whitney(usable, family_id),
        missing_handling="independent_complete_cases",
        confidence_level=spec.confidence_level,
    )


def _run_friedman(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    if not spec.pairing_key or spec.pairing_key not in data.columns:
        return _blocked(spec.method, "PAIRING_KEY_MISSING", "not_started")
    if spec.group_field not in data.columns:
        return _blocked(spec.method, "GROUP_FIELD_MISSING", "not_started")
    value_field = spec.outcome if spec.outcome in data.columns else spec.value_field
    if value_field not in data.columns:
        return _blocked(spec.method, "OUTCOME_FIELD_MISSING", "not_started")
    pivot = data.pivot_table(
        index=spec.pairing_key,
        columns=spec.group_field,
        values=value_field,
        aggfunc="first",
    ).dropna(axis=0, how="any")
    if len(pivot) < 2 or pivot.shape[1] < 3:
        return _blocked(spec.method, "INSUFFICIENT_COMPLETE_BLOCKS", "complete_subject_blocks")
    arrays = [pivot[column].to_numpy(dtype=float) for column in pivot.columns]
    test = stats.friedmanchisquare(*arrays)
    kendall_w = float(test.statistic) / (len(pivot) * (pivot.shape[1] - 1))
    pair_rows: list[AnalysisResult] = []
    raw_p_values: list[float] = []
    columns = [str(column) for column in pivot.columns]
    for left_index, left_name in enumerate(columns):
        for right_name in columns[left_index + 1 :]:
            row = wilcoxon_two_group(
                pivot[left_name].to_numpy(),
                pivot[right_name].to_numpy(),
                confidence=spec.confidence_level or 0.95,
            ).model_copy(
                update={
                    "contrast": f"{left_name} - {right_name}",
                    "family_id": spec.family_id or spec.analysis_id,
                    "adjustment_method": "holm",
                }
            )
            pair_rows.append(row)
            raw_p_values.append(row.p_value if row.p_value is not None else 1.0)
    adjusted = adjust_pvalues(raw_p_values, method="holm")
    pair_rows = [
        row.model_copy(update={"adjusted_p_value": value})
        for row, value in zip(pair_rows, adjusted)
    ]
    return AnalysisResult(
        method="friedman",
        n_pairs=len(pivot),
        statistic=float(test.statistic),
        p_value=float(test.pvalue),
        effect_size_name="kendall_w",
        effect_size=kendall_w,
        family_id=spec.family_id or spec.analysis_id,
        post_hoc=pair_rows,
        analyzed_ids=[str(value) for value in pivot.index.tolist()],
        missing_handling="complete_subject_blocks",
        confidence_level=spec.confidence_level,
    )


def _run_mixed_effects(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    if not spec.pairing_key or spec.pairing_key not in data.columns:
        return _blocked(spec.method, "PAIRING_KEY_MISSING", "not_started")
    value_field = spec.outcome if spec.outcome in data.columns else spec.value_field
    required = [value_field, spec.group_field, spec.pairing_key]
    if any(field not in data.columns for field in required):
        return _blocked(spec.method, "MODEL_FIELD_MISSING", "not_started")
    working = data.loc[:, required].dropna().copy()
    if working[spec.pairing_key].nunique() < 3:
        return _blocked(spec.method, "INSUFFICIENT_SUBJECTS", "mixed_model_available_cases")
    try:
        full = mixedlm(
            f"{value_field} ~ C({spec.group_field})",
            working,
            groups=working[spec.pairing_key],
        ).fit(reml=False, method="lbfgs", disp=False)
        null = mixedlm(
            f"{value_field} ~ 1", working, groups=working[spec.pairing_key]
        ).fit(reml=False, method="lbfgs", disp=False)
    except (ValueError, np.linalg.LinAlgError):
        return _blocked(spec.method, "MIXED_MODEL_FIT_FAILED", "mixed_model_available_cases")
    likelihood_ratio = max(0.0, 2 * (float(full.llf) - float(null.llf)))
    degrees_freedom = max(1, len(full.fe_params) - len(null.fe_params))
    p_value = float(stats.chi2.sf(likelihood_ratio, degrees_freedom))
    coefficients = full.fe_params.iloc[1:]
    effect = float(coefficients.abs().max()) if not coefficients.empty else 0.0
    return AnalysisResult(
        method="mixed_effects",
        statistic=likelihood_ratio,
        p_value=p_value,
        effect_size_name=spec.effect_size,
        effect_size=effect,
        analyzed_ids=[str(value) for value in working[spec.pairing_key].unique().tolist()],
        missing_handling="mixed_model_available_cases",
        confidence_level=spec.confidence_level,
    )


def _run_categorical(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    grouped = _grouped_values(spec, data)
    if isinstance(grouped, AnalysisResult):
        return grouped
    _, working = grouped
    table = pd.crosstab(working["_analysis_group"], working["_analysis_value"])
    if table.shape[0] < 2 or table.shape[1] < 2:
        return _blocked(spec.method, "DEGENERATE_CONTINGENCY_TABLE", "complete_cases")
    if spec.method == "fisher_exact":
        if table.shape != (2, 2):
            return _blocked(spec.method, "FISHER_REQUIRES_2X2", "complete_cases")
        odds_ratio, p_value = stats.fisher_exact(table.to_numpy())
        return AnalysisResult(
            method="fisher_exact",
            statistic=float(odds_ratio),
            p_value=float(p_value),
            effect_size_name="odds_ratio",
            effect_size=float(odds_ratio),
            missing_handling="complete_cases",
            confidence_level=spec.confidence_level,
        )
    chi_square_raw, p_value_raw, _, _ = stats.chi2_contingency(table.to_numpy())
    chi_square = float(chi_square_raw)  # type: ignore[arg-type]
    p_value = float(p_value_raw)  # type: ignore[arg-type]
    n_total = int(table.to_numpy().sum())
    denominator = max(1, min(table.shape) - 1)
    cramers_v = math.sqrt(chi_square / (n_total * denominator))
    return AnalysisResult(
        method="chi_square",
        statistic=chi_square,
        p_value=p_value,
        effect_size_name="cramers_v",
        effect_size=cramers_v,
        missing_handling="complete_cases",
        confidence_level=spec.confidence_level,
    )


def _run_mcnemar(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    if not spec.pairing_key or spec.pairing_key not in data.columns:
        return _blocked(spec.method, "PAIRING_KEY_MISSING", "not_started")
    value_field = spec.outcome if spec.outcome in data.columns else spec.value_field
    required = [spec.pairing_key, spec.group_field, value_field]
    if any(field not in data.columns for field in required):
        return _blocked(spec.method, "MODEL_FIELD_MISSING", "not_started")
    pivot = data.pivot_table(
        index=spec.pairing_key,
        columns=spec.group_field,
        values=value_field,
        aggfunc="first",
    ).dropna()
    if pivot.shape[1] != 2 or len(pivot) == 0:
        return _blocked(spec.method, "MCNEMAR_REQUIRES_TWO_PAIRED_CONDITIONS", "complete_pairs")
    contingency = pd.crosstab(pivot.iloc[:, 0].astype(bool), pivot.iloc[:, 1].astype(bool))
    contingency = contingency.reindex(index=[False, True], columns=[False, True], fill_value=0)
    contingency_values = contingency.to_numpy(dtype=int)
    result = mcnemar(contingency_values, exact=True)
    discordant = int(contingency_values[0, 1] + contingency_values[1, 0])
    effect = (
        float(contingency_values[1, 0] - contingency_values[0, 1]) / discordant
        if discordant
        else 0.0
    )
    return AnalysisResult(
        method="mcnemar",
        n_pairs=len(pivot),
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        effect_size_name="paired_risk_difference_direction",
        effect_size=effect,
        analyzed_ids=[str(value) for value in pivot.index.tolist()],
        missing_handling="complete_pairs",
        confidence_level=spec.confidence_level,
    )


def _run_survival(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    if not spec.duration_field or spec.duration_field not in data.columns:
        return _blocked(spec.method, "DURATION_FIELD_MISSING", "not_started")
    if not spec.event_status_field or spec.event_status_field not in data.columns:
        return _blocked(spec.method, "EVENT_STATUS_MISSING", "not_started")
    if spec.group_field not in data.columns:
        return _blocked(spec.method, "GROUP_FIELD_MISSING", "not_started")
    working = data.loc[
        :, [spec.duration_field, spec.event_status_field, spec.group_field]
    ].dropna()
    group_names = sorted(working[spec.group_field].astype("string").unique().tolist())
    if len(group_names) != 2:
        return _blocked(spec.method, "LOGRANK_REQUIRES_TWO_GROUPS", "complete_cases")
    left = working[spec.group_field].astype("string").eq(group_names[0])
    right = working[spec.group_field].astype("string").eq(group_names[1])
    logrank = logrank_test(
        working.loc[left, spec.duration_field],
        working.loc[right, spec.duration_field],
        event_observed_A=working.loc[left, spec.event_status_field],
        event_observed_B=working.loc[right, spec.event_status_field],
    )
    cox_data = working.rename(
        columns={spec.duration_field: "_duration", spec.event_status_field: "_event"}
    ).copy()
    cox_data["_group_indicator"] = cox_data[spec.group_field].astype("string").eq(
        group_names[1]
    ).astype(int)
    try:
        cox = CoxPHFitter(penalizer=0.01).fit(
            cox_data[["_duration", "_event", "_group_indicator"]],
            duration_col="_duration",
            event_col="_event",
        )
        hazard_ratio = float(cox.hazard_ratios_["_group_indicator"])
        confidence_interval = cox.confidence_intervals_.loc["_group_indicator"]
        ci_lower = float(np.exp(confidence_interval.iloc[0]))
        ci_upper = float(np.exp(confidence_interval.iloc[1]))
    except (ValueError, np.linalg.LinAlgError):
        return _blocked(spec.method, "COX_MODEL_FIT_FAILED", "complete_cases")
    return AnalysisResult(
        method="kaplan_meier_logrank",
        n_a=int(left.sum()),
        n_b=int(right.sum()),
        statistic=float(logrank.test_statistic),
        p_value=float(logrank.p_value),
        effect_size_name="hazard_ratio",
        effect_size=hazard_ratio,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        contrast=f"{group_names[1]} vs {group_names[0]}",
        missing_handling="complete_cases",
        confidence_level=spec.confidence_level,
    )


def run_comparison(spec: AnalysisSpec, data: pd.DataFrame) -> AnalysisResult:
    """Dispatch a validated plan item to a deterministic statistical implementation."""

    if spec.outcome_type == "time_to_event":
        return _copy_metadata(_run_survival(spec, data), spec)
    if spec.method == "friedman":
        return _copy_metadata(_run_friedman(spec, data), spec)
    if spec.method == "mixed_effects":
        return _copy_metadata(_run_mixed_effects(spec, data), spec)
    if spec.method == "mcnemar":
        return _copy_metadata(_run_mcnemar(spec, data), spec)
    if spec.outcome_type in {"binary", "categorical"}:
        return _copy_metadata(_run_categorical(spec, data), spec)

    grouped = _grouped_values(spec, data)
    if isinstance(grouped, AnalysisResult):
        return _copy_metadata(grouped, spec)
    groups, _ = grouped
    if spec.method == "welch_anova":
        return _copy_metadata(_run_welch_anova(spec, groups), spec)
    if spec.method == "kruskal_wallis":
        return _copy_metadata(_run_kruskal_wallis(spec, groups), spec)
    if len(groups) != 2:
        return _copy_metadata(
            _blocked(spec.method, "TWO_GROUP_METHOD_REQUIRES_TWO_GROUPS", "not_started"),
            spec,
        )
    left_name, right_name = sorted(groups)
    left = groups[left_name]
    right = groups[right_name]
    if spec.method == "welch_t":
        result = welch_two_group(left, right, confidence=spec.confidence_level or 0.95)
    elif spec.method == "mann_whitney":
        result = mann_whitney_two_group(
            left, right, confidence=spec.confidence_level or 0.95
        )
    else:
        return _copy_metadata(_blocked(spec.method, "METHOD_NOT_IMPLEMENTED", "not_started"), spec)
    return _copy_metadata(
        result.model_copy(update={"contrast": f"{left_name} - {right_name}"}), spec
    )
