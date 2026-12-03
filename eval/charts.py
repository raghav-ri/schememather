"""Lightweight SVG chart generator for evaluation reports (zero external GUI dependencies)."""

from __future__ import annotations

from pathlib import Path


def render_bar_chart_svg(
    title: str,
    labels: list[str],
    values: list[float],
    *,
    max_value: float = 1.0,
    bar_color: str = "#14539a",
) -> str:
    """Render a clean horizontal bar chart SVG string."""
    width = 680
    row_h = 36
    top_pad = 48
    left_pad = 190
    bar_max_w = 400
    height = top_pad + len(labels) * row_h + 24

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff" stroke="#e2e8f0" rx="8"/>',
        f'<text x="20" y="30" font-family="Arial, sans-serif" font-size="16" font-weight="bold" fill="#0f172a">{title}</text>',
    ]

    for idx, (lbl, val) in enumerate(zip(labels, values, strict=False)):
        y = top_pad + idx * row_h
        ratio = max(0.0, min(1.0, val / max_value if max_value > 0 else 0.0))
        bw = round(ratio * bar_max_w, 1)
        lines.append(
            f'<text x="20" y="{y + 20}" font-family="Arial, sans-serif" font-size="12" fill="#334155">{lbl}</text>'
        )
        lines.append(
            f'<rect x="{left_pad}" y="{y + 6}" width="{bar_max_w}" height="18" fill="#f1f5f9" rx="4"/>'
        )
        lines.append(
            f'<rect x="{left_pad}" y="{y + 6}" width="{bw}" height="18" fill="{bar_color}" rx="4"/>'
        )
        lines.append(
            f'<text x="{left_pad + bar_max_w + 12}" y="{y + 20}" font-family="Arial, sans-serif" font-size="12" font-weight="bold" fill="#0f172a">{val:.3f}</text>'
        )

    lines.append("</svg>")
    return "\n".join(lines)


def write_eval_charts(
    output_dir: Path,
    *,
    system_scores: dict[str, float],
    fairness_groups: dict[str, dict[str, dict[str, float]]],
) -> list[Path]:
    """Write comparison and fairness SVG charts to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    comp_path = output_dir / "system_comparison.svg"
    comp_path.write_text(
        render_bar_chart_svg(
            "System Comparison (Precision@5)",
            list(system_scores.keys()),
            list(system_scores.values()),
        ),
        encoding="utf-8",
    )

    f_labels: list[str] = []
    f_vals: list[float] = []
    for axis, groups in fairness_groups.items():
        for g_name, stats in groups.items():
            f_labels.append(f"{axis}: {g_name}")
            f_vals.append(float(stats["accuracy"]))

    fair_path = output_dir / "fairness_by_group.svg"
    fair_path.write_text(
        render_bar_chart_svg(
            "Eligibility Accuracy by Demographic & Language Group",
            f_labels,
            f_vals,
            bar_color="#0f766e",
        ),
        encoding="utf-8",
    )
    return [comp_path, fair_path]
