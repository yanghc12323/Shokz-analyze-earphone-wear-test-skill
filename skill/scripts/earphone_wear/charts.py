"""Deterministic, evidence-linked figures for wear-test reports."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Sequence
from pathlib import Path

import matplotlib
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

matplotlib.use("Agg")
from matplotlib import pyplot as plt

PALETTE = ("#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00")
FIGURE_SIZE = (7.2, 4.5)
FIGURE_DPI = 160


class ChartArtifact(BaseModel):
    """Chart file metadata sufficient to trace and audit report evidence."""

    model_config = ConfigDict(extra="forbid")

    chart_id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    path: Path
    svg_path: Path
    source_metric: str = Field(min_length=1)
    sample_count: int = Field(ge=0)
    unit: str | None = None
    scale_min: float | None = None
    scale_max: float | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    svg_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    caption: str = Field(min_length=1)


def _slug(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip("-.")
    return slug or "metric"


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _save(
    fig: matplotlib.figure.Figure,
    *,
    output_dir: Path,
    stem: str,
    kind: str,
    metric: str,
    sample_count: int,
    caption: str,
    unit: str | None = None,
    scale_min: float | None = None,
    scale_max: float | None = None,
) -> ChartArtifact:
    output_dir.mkdir(parents=True, exist_ok=True)
    png_path = output_dir / f"{stem}.png"
    svg_path = output_dir / f"{stem}.svg"
    fig.set_size_inches(*FIGURE_SIZE)
    fig.tight_layout()
    fig.savefig(
        png_path,
        dpi=FIGURE_DPI,
        bbox_inches="tight",
        metadata={"Software": "earphone-wear-test-skill"},
    )
    with matplotlib.rc_context({"svg.hashsalt": "earphone-wear-test-skill-v1"}):
        fig.savefig(
            svg_path,
            format="svg",
            bbox_inches="tight",
            metadata={"Date": None, "Creator": "earphone-wear-test-skill"},
        )
    plt.close(fig)
    return ChartArtifact(
        chart_id=stem,
        kind=kind,
        path=png_path,
        svg_path=svg_path,
        source_metric=metric,
        sample_count=sample_count,
        unit=unit,
        scale_min=scale_min,
        scale_max=scale_max,
        sha256=_hash(png_path),
        svg_sha256=_hash(svg_path),
        caption=caption,
    )


def distribution_plot(
    frame: pd.DataFrame,
    *,
    metric: str,
    output_dir: Path,
    group_field: str = "group_id",
    value_field: str = "value",
    unit: str | None = None,
    scale_min: float | None = None,
    scale_max: float | None = None,
) -> ChartArtifact:
    """Draw distribution-first box/point evidence with explicit sample count."""

    clean = frame[[group_field, value_field]].dropna().copy()
    clean[group_field] = clean[group_field].astype(str)
    clean[value_field] = pd.to_numeric(clean[value_field], errors="coerce")
    clean = clean.dropna()
    groups = sorted(clean[group_field].unique())
    values = [clean.loc[clean[group_field] == group, value_field].to_numpy() for group in groups]

    fig, axis = plt.subplots()
    box = axis.boxplot(values, tick_labels=groups, patch_artist=True, widths=0.5)
    for index, patch in enumerate(box["boxes"]):
        patch.set_facecolor(PALETTE[index % len(PALETTE)])
        patch.set_alpha(0.35)
    for index, group_values in enumerate(values, start=1):
        if len(group_values) == 1:
            offsets = [0.0]
        else:
            offsets = [(-0.12 + 0.24 * i / (len(group_values) - 1)) for i in range(len(group_values))]
        axis.scatter(
            [index + offset for offset in offsets],
            group_values,
            color=PALETTE[(index - 1) % len(PALETTE)],
            edgecolor="white",
            linewidth=0.5,
            zorder=3,
        )
    axis.set_title(f"{metric} distribution (n={len(clean)})")
    axis.set_xlabel(group_field)
    axis.set_ylabel(f"{metric} ({unit})" if unit else metric)
    if scale_min is not None and scale_max is not None:
        axis.set_ylim(scale_min, scale_max)
    axis.grid(axis="y", color="#D9D9D9", linewidth=0.7)
    caption = f"Distribution of {metric}; n={len(clean)} observations."
    return _save(
        fig,
        output_dir=output_dir,
        stem=f"{_slug(metric)}_distribution",
        kind="distribution",
        metric=metric,
        sample_count=len(clean),
        caption=caption,
        unit=unit,
        scale_min=scale_min,
        scale_max=scale_max,
    )


def paired_change_plot(
    frame: pd.DataFrame,
    *,
    metric: str,
    condition_order: tuple[str, str],
    output_dir: Path,
    participant_field: str = "participant_id",
    condition_field: str = "condition_id",
    value_field: str = "value",
    unit: str | None = None,
    scale_min: float | None = None,
    scale_max: float | None = None,
) -> ChartArtifact:
    """Draw within-participant changes using complete pairs only."""

    pivot = frame.pivot_table(
        index=participant_field,
        columns=condition_field,
        values=value_field,
        aggfunc="first",
    )
    complete = pivot.reindex(columns=list(condition_order)).dropna()
    fig, axis = plt.subplots()
    for _, row in complete.sort_index().iterrows():
        axis.plot((0, 1), row.to_numpy(dtype=float), color="#7F7F7F", alpha=0.65, linewidth=1)
        axis.scatter((0, 1), row.to_numpy(dtype=float), color=(PALETTE[0], PALETTE[1]), zorder=3)
    axis.set_xticks((0, 1), condition_order)
    axis.set_title(f"{metric} paired change ({len(complete)} complete pairs)")
    axis.set_ylabel(f"{metric} ({unit})" if unit else metric)
    if scale_min is not None and scale_max is not None:
        axis.set_ylim(scale_min, scale_max)
    axis.grid(axis="y", color="#D9D9D9", linewidth=0.7)
    caption = f"Paired change in {metric}; {len(complete)} complete pairs."
    return _save(
        fig,
        output_dir=output_dir,
        stem=f"{_slug(metric)}_paired-change",
        kind="paired_change",
        metric=metric,
        sample_count=len(complete),
        caption=caption,
        unit=unit,
        scale_min=scale_min,
        scale_max=scale_max,
    )


def categorical_incidence_plot(
    frame: pd.DataFrame,
    *,
    category_field: str,
    metric: str,
    output_dir: Path,
    participant_field: str = "participant_id",
) -> ChartArtifact:
    """Plot event incidence based on unique participants, not raw mentions."""

    clean = frame[[participant_field, category_field]].dropna().drop_duplicates()
    counts = clean.groupby(category_field, sort=True)[participant_field].nunique().sort_values()
    participants = int(clean[participant_field].nunique())
    fig, axis = plt.subplots()
    axis.barh(counts.index.astype(str), counts.to_numpy(), color=PALETTE[0])
    axis.set_title(f"{metric} incidence (n={participants} participants)")
    axis.set_xlabel("Unique participants")
    axis.set_ylabel(category_field)
    axis.grid(axis="x", color="#D9D9D9", linewidth=0.7)
    caption = f"{metric} incidence across {participants} unique participants."
    return _save(
        fig,
        output_dir=output_dir,
        stem=f"{_slug(metric)}_incidence",
        kind="categorical_incidence",
        metric=metric,
        sample_count=participants,
        caption=caption,
        unit="participants",
        scale_min=0,
        scale_max=float(participants),
    )


def discomfort_location_plot(
    frame: pd.DataFrame,
    *,
    metric: str,
    output_dir: Path,
    location_field: str = "body_region",
    participant_field: str = "participant_id",
) -> ChartArtifact:
    """Plot discomfort locations using unique-participant incidence."""

    return categorical_incidence_plot(
        frame,
        category_field=location_field,
        metric=metric,
        output_dir=output_dir,
        participant_field=participant_field,
    ).model_copy(update={"kind": "discomfort_location"})


def kaplan_meier_plot(
    frame: pd.DataFrame,
    *,
    metric: str,
    output_dir: Path,
    duration_field: str,
    event_field: str,
    group_field: str = "group_id",
    unit: str = "minutes",
) -> ChartArtifact:
    """Plot Kaplan-Meier curves while preserving censored observations."""

    from lifelines import KaplanMeierFitter  # type: ignore[import-untyped]

    clean = frame[[duration_field, event_field, group_field]].dropna().copy()
    fig, axis = plt.subplots()
    for index, (group, subset) in enumerate(clean.groupby(group_field, sort=True)):
        fitter = KaplanMeierFitter(label=str(group))
        fitter.fit(
            pd.to_numeric(subset[duration_field]),
            event_observed=subset[event_field].astype(bool),
        )
        fitter.plot_survival_function(ax=axis, ci_show=True, color=PALETTE[index % len(PALETTE)])
    axis.set_title(f"{metric} time-to-event (n={len(clean)})")
    axis.set_xlabel(unit)
    axis.set_ylabel("Event-free proportion")
    axis.set_ylim(0, 1.02)
    axis.grid(color="#D9D9D9", linewidth=0.7)
    caption = f"Kaplan-Meier estimate for {metric}; n={len(clean)}, censoring retained."
    return _save(
        fig,
        output_dir=output_dir,
        stem=f"{_slug(metric)}_kaplan-meier",
        kind="kaplan_meier",
        metric=metric,
        sample_count=len(clean),
        caption=caption,
        unit=unit,
        scale_min=0,
        scale_max=1,
    )


def write_chart_manifest(artifacts: Sequence[ChartArtifact], path: Path) -> Path:
    """Write a deterministic manifest with paths relative to the manifest."""

    path.parent.mkdir(parents=True, exist_ok=True)
    charts: list[dict[str, object]] = []
    for artifact in artifacts:
        entry = artifact.model_dump(mode="json")
        entry["path"] = Path(os.path.relpath(artifact.path, path.parent)).as_posix()
        entry["svg_path"] = Path(os.path.relpath(artifact.svg_path, path.parent)).as_posix()
        charts.append(entry)
    payload = {"schema_version": "1.0", "charts": charts}
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path
