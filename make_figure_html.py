"""
CSV(저자명·발행년도·제목 + 가로·세로 축 열)로부터 Plotly 히트맵을 만들고
단일 HTML 파일로 저장합니다. 논문에는 이 HTML의 URL(또는 DOI 연결)만 안내하면 됩니다.

사용 예:
  python make_figure_html.py
  python make_figure_html.py --input mydata.csv --output figure.html --x 가로축 --y 세로축
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

AUTHOR_KEYS = ("저자명", "author", "Author", "저자")
YEAR_KEYS = ("발행년도", "연도", "year", "Year", "출판년")
TITLE_KEYS = ("제목", "title", "Title", "논문명")


def _find_col(columns: list[str], keys: tuple[str, ...]) -> str | None:
    colset = {c.strip(): c for c in columns}
    for k in keys:
        if k in colset:
            return colset[k]
    lower = {c.lower().strip(): c for c in columns}
    for k in keys:
        lk = k.lower()
        if lk in lower:
            return lower[lk]
    return None


def _year_display(v) -> str:
    if pd.isna(v):
        return "?"
    try:
        if float(v) == int(float(v)):
            return str(int(float(v)))
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return s if s else "?"


def _format_entry(author: str, year_val, title: str) -> str:
    a = "" if pd.isna(author) else str(author).strip()
    t = "" if pd.isna(title) else str(title).strip()
    y = _year_display(year_val)
    return f"{a}({y}), {t}"


def load_table(path: Path) -> pd.DataFrame:
    path = path.expanduser()
    suffix = path.suffix.lower()
    if suffix == ".csv":
        for enc in ("utf-8-sig", "utf-8", "cp949"):
            try:
                return pd.read_csv(path, encoding=enc)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(path, encoding="utf-8", errors="replace")
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path)
    raise SystemExit(f"지원하지 않는 형식입니다: {path}")


def build_matrices(
    df: pd.DataFrame, col_x: str, col_y: str, ca: str, cy: str, ct: str
) -> tuple[list[str], list[str], list[list[float]], list[list[str]]]:
    work = df.copy()
    work[col_x] = work[col_x].fillna("(값 없음)").map(lambda v: str(v).strip() or "(값 없음)")
    work[col_y] = work[col_y].fillna("(값 없음)").map(lambda v: str(v).strip() or "(값 없음)")

    xs = sorted(work[col_x].unique().tolist())
    ys = sorted(work[col_y].unique().tolist(), reverse=True)
    xi = {v: i for i, v in enumerate(xs)}
    yi = {v: i for i, v in enumerate(ys)}
    z = [[0.0 for _ in xs] for _ in ys]
    hover = [["" for _ in xs] for _ in ys]

    for (gx, gy), sub in work.groupby([col_x, col_y], dropna=False):
        gx_s, gy_s = str(gx), str(gy)
        sub_sorted = sub.sort_values(by=[cy, ct], na_position="last")
        entries = [_format_entry(row[ca], row[cy], row[ct]) for _, row in sub_sorted.iterrows()]
        if len(entries) == 1:
            lines = [entries[0]]
        else:
            lines = [f"{n}. {t}" for n, t in enumerate(entries, start=1)]
        i, j = yi[gy_s], xi[gx_s]
        z[i][j] = float(len(sub))
        hover[i][j] = "<br>".join(lines) if lines else ""

    return xs, ys, z, hover


def resolve_axes(df: pd.DataFrame, ca: str, cy: str, ct: str, arg_x: str | None, arg_y: str | None):
    reserved = {ca, cy, ct}
    candidates = [c for c in df.columns if c not in reserved]
    if len(candidates) < 2:
        raise SystemExit("가로·세로 축으로 쓸 열이 부족합니다 (저자·연도·제목 외 열 2개 이상 필요).")

    if arg_x and arg_x not in candidates:
        raise SystemExit(f"--x 열을 찾을 수 없습니다: {arg_x!r}. 가능: {candidates}")
    if arg_y and arg_y not in candidates:
        raise SystemExit(f"--y 열을 찾을 수 없습니다: {arg_y!r}. 가능: {candidates}")

    if arg_x and arg_y and arg_x == arg_y:
        raise SystemExit("--x 와 --y 는 서로 다른 열이어야 합니다.")

    if arg_x and arg_y:
        return arg_x, arg_y

    default_x = "가로축" if "가로축" in candidates else candidates[0]
    others = [c for c in candidates if c != default_x]
    default_y = "세로축" if "세로축" in others else others[0]
    if arg_x:
        col_x = arg_x
        rest = [c for c in candidates if c != col_x]
        col_y = arg_y if arg_y else (default_y if default_y in rest else rest[0])
    elif arg_y:
        col_y = arg_y
        rest = [c for c in candidates if c != col_y]
        col_x = default_x if default_x in rest else rest[0]
    else:
        col_x, col_y = default_x, default_y

    return col_x, col_y


def make_figure(
    xs: list[str],
    ys: list[str],
    z: list[list[float]],
    hover: list[list[str]],
    col_x: str,
    col_y: str,
    title: str,
    colorscale: str,
) -> go.Figure:
    fig = go.Figure(
        data=go.Heatmap(
            z=z,
            x=xs,
            y=ys,
            colorscale=colorscale,
            hovertext=hover,
            hoverinfo="text",
            colorbar=dict(title="건수"),
        )
    )
    fig.update_layout(
        title=title or None,
        xaxis_title=col_x,
        yaxis_title=col_y,
        margin=dict(l=80, r=40, t=60 if title else 40, b=80),
        height=520 + 12 * len(ys),
        yaxis=dict(autorange="reversed"),
    )
    return fig


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    default_csv = here / "sample_data.csv"

    p = argparse.ArgumentParser(description="히트맵을 Plotly 단일 HTML로 저장합니다.")
    p.add_argument("--input", "-i", type=Path, default=default_csv, help="CSV 또는 Excel 경로")
    p.add_argument("--output", "-o", type=Path, default=here / "heatmap_interactive.html", help="출력 HTML 경로")
    p.add_argument("--x", dest="col_x", default=None, help="가로축 열 이름 (미지정 시 자동)")
    p.add_argument("--y", dest="col_y", default=None, help="세로축 열 이름 (미지정 시 자동)")
    p.add_argument("--title", default="문헌 히트맵 (호버: 서지)", help="그림 제목")
    p.add_argument("--colorscale", default="Viridis", help="Plotly colorscale 이름")
    p.add_argument("--include_plotlyjs", default="cdn", choices=("cdn", "inline"), help="cdn=용량 작음, inline=오프라인 단일 파일")
    args = p.parse_args(argv)

    df = load_table(args.input)
    df.columns = [str(c).strip() for c in df.columns]

    c_author = _find_col(list(df.columns), AUTHOR_KEYS)
    c_year = _find_col(list(df.columns), YEAR_KEYS)
    c_title = _find_col(list(df.columns), TITLE_KEYS)
    if not (c_author and c_year and c_title):
        print("필수 열을 찾지 못했습니다: 저자명·발행년도(연도)·제목", file=sys.stderr)
        return 1

    col_x, col_y = resolve_axes(df, c_author, c_year, c_title, args.col_x, args.col_y)
    xs, ys, z, hover = build_matrices(df, col_x, col_y, c_author, c_year, c_title)
    fig = make_figure(xs, ys, z, hover, col_x, col_y, args.title, args.colorscale)

    include = True if args.include_plotlyjs == "inline" else "cdn"
    fig.write_html(
        args.output,
        include_plotlyjs=include,
        full_html=True,
        config={"displayModeBar": True, "responsive": True},
    )
    print(f"저장 완료: {args.output.resolve()}")
    print(f"가로축: {col_x}, 세로축: {col_y}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
