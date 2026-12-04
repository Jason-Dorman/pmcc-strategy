"""`pmcc export`: the site's data, from committed results (ARCHITECTURE §12, Spec › Site and UI).

The export directory is rebuilt whole on every export:

- `schema/*.schema.json`, one per result model (`pmcc.export.schema`), which the site's
  `gen:types` turns into TypeScript (INV-14);
- every results file, copied byte for byte, once it passes `pmcc verify` (a dirty tree is allowed
  here, so a local preview works; CI's verify step keeps dirty results off the published site);
- `index.json`: what exists, per symbol with the starting cash its PMCC runs share and its
  wheel runs (each with its own starting cash, WD-10), and the window and r every run shares;
- `rules.json`: each strategy's and variant's rules, rendered from the config it ran with, each
  variant's changes against its strategy, and each run's family, from the robustness tables that
  hold it (the Trade rules page; DEC-52, P7-03).

Both are derived from the results at export time rather than committed, so neither can disagree
with the runs it describes.

The wheel's results (`{SYM}/wheel*.json`, W2-03) are verified and copied like every other file,
for the wheel's pages (W4-01, WD-22). The pages read their rules from the result itself, so
`rules.json` stays the PMCC's.

Given the repo root (`live`), the export also writes `live.json`, the live wheel's page
(`pmcc.export.live`, L4-01), and the index names it. If the root holds the volatility thesis's
`live/thesis/thesis.json` (T3-01), the export checks it against its model and writes it as
`thesis.json`, which the index names too; a file that fails the check stops the export. The CORP
research's results page, `research/conditional_option_risk_pricing/results/corp.json` (a personal
backtest), is checked and published the same way, as `corp.json`.
"""

import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import final

from pmcc.config.kinds import SPEC_RULE_IDS
from pmcc.config.matrix import Family
from pmcc.config.strategy import Rule
from pmcc.export import canonical
from pmcc.export.analytics_models import SYMBOL_FILES, Robustness
from pmcc.export.corp_models import Corp
from pmcc.export.live import CONFIG, LIVE, LiveDataError, build_live, wheel_run
from pmcc.export.live_models import Live
from pmcc.export.models import RunResult
from pmcc.export.schema import SCHEMA_DIR, write_schemas
from pmcc.export.site_models import (
    Index,
    IndexRun,
    IndexSymbol,
    IndexWheelRun,
    RuleChange,
    RuleOut,
    Rules,
    StrategyRules,
)
from pmcc.export.thesis_models import Thesis
from pmcc.export.verify import UNIVERSE_DIR, Problem, kind_of, verify
from pmcc.export.wheel_models import WheelResult
from pmcc.live.config import LiveConfigError, load_live_config

INDEX, RULES, THESIS, CORP = "index.json", "rules.json", "thesis.json", "corp.json"
THESIS_SOURCE = Path("live") / "thesis" / THESIS  # where `thesis run` writes it
CORP_SOURCE = Path("research") / "conditional_option_risk_pricing" / "results" / CORP
PUBLISHABLE_ONLY = "git_dirty"  # the one verify check a local export lets through


class ExportError(Exception):
    """Results that can't be exported, or an export directory that isn't one."""


# ---- the export ---------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Exported:
    runs: int
    symbols: int
    files: int  # results files copied
    unpublishable: tuple[str, ...]  # runs from a dirty tree: fine to preview, refused by verify


@final
@dataclass(frozen=True, slots=True)
class _Loaded:
    path: str  # relative to the results directory
    result: RunResult


@final
@dataclass(frozen=True, slots=True)
class _LoadedWheel:
    path: str
    result: WheelResult


def export_site(results: Path, out: Path, live: Path | None = None) -> Exported:
    """Rebuild `out` from `results`, with `live.json` from the repo root `live` if given.
    Raises `ExportError`, before touching `out`, if a results file fails verification (a
    dirty tree aside), the runs don't share one window and r, a symbol's runs don't share one
    starting cash, or the live wheel's files can't be read."""
    verified = verify(results)
    refused = [p for p in verified.problems if p.check != PUBLISHABLE_ONLY]
    if refused:
        raise ExportError(_problems(refused))
    runs, wheels = _runs(results), _wheels(results)
    if not runs:
        raise ExportError(f"{results} holds no runs to export")
    extras = _extras(results)
    page = None if live is None else _live(live, wheels)
    thesis = None if live is None else _thesis(live)
    corp = None if live is None else _corp(live)
    index = build_index(runs, extras, wheels, live=page is not None, thesis=thesis is not None,
                        corp=corp is not None)  # fmt: skip
    rules = build_rules(runs, families(results, extras))
    _clear(out)
    write_schemas(out)
    copied = _copy(results, out)
    (out / INDEX).write_bytes(canonical.to_bytes(index.model_dump()))
    (out / RULES).write_bytes(canonical.to_bytes(rules.model_dump()))
    if page is not None:
        (out / LIVE).write_bytes(canonical.to_bytes(page.model_dump()))
    if thesis is not None:
        (out / THESIS).write_bytes(canonical.to_bytes(thesis.model_dump(mode="json")))
    if corp is not None:
        (out / CORP).write_bytes(canonical.to_bytes(corp.model_dump(mode="json")))
    dirty = sorted({p.path for p in verified.problems if p.check == PUBLISHABLE_ONLY})
    return Exported(len(runs) + len(wheels), len(index.symbols), copied, tuple(dirty))


def build_index(runs: Sequence[_Loaded], extras: Sequence[str],
                wheels: Sequence[_LoadedWheel] = (), live: bool = False,
                thesis: bool = False, corp: bool = False) -> Index:  # fmt: skip
    first = runs[0].result
    for run in (*runs, *wheels):
        _check_shared(first, run.path, run.result)
    symbols = sorted(
        {run.result.manifest.symbol for run in (*runs, *wheels)}
        | {Path(p).parent.name for p in extras if Path(p).parent.name != UNIVERSE_DIR}
    )
    return Index(
        pmcc_version=version("pmcc"),
        window=first.config.window,
        risk_free_rate=first.config.risk_free_rate,
        symbols=tuple(_symbol(s, runs, extras, wheels) for s in symbols),
        universe=_files_in(UNIVERSE_DIR, extras),
        live=LIVE if live else None,
        thesis=THESIS if thesis else None,
        corp=CORP if corp else None,
    )


def _live(root: Path, wheels: Sequence[_LoadedWheel]) -> Live:
    """The live wheel's page from the repo root `root`, its config included, and its backtest
    from the wheel's own run."""
    try:
        config = load_live_config(root / CONFIG)
        found = wheel_run(config.symbol, [(w.path, w.result) for w in wheels])
        return build_live(root, config, found)
    except (LiveConfigError, LiveDataError, OSError) as exc:
        raise ExportError(f"the live wheel's page: {exc}") from exc


def _thesis(root: Path) -> Thesis | None:
    """The thesis's page from `root/live/thesis/thesis.json`, or None before its first run."""
    path = root / THESIS_SOURCE
    if not path.is_file():
        return None
    try:
        return Thesis.model_validate_json(path.read_bytes())
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ExportError(f"the thesis's page, {path.as_posix()}: {exc}") from exc


def _corp(root: Path) -> Corp | None:
    """The CORP research's page from `root`'s results, or None before its first run."""
    path = root / CORP_SOURCE
    if not path.is_file():
        return None
    try:
        return Corp.model_validate_json(path.read_bytes())
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ExportError(f"the CORP research's page, {path.as_posix()}: {exc}") from exc


def _files_in(folder: str, extras: Sequence[str]) -> dict[str, str]:
    """The analytics files in `folder`, by name."""
    return {Path(p).stem: p for p in extras if Path(p).parent.name == folder}


def _check_shared(first: RunResult, path: str, result: RunResult | WheelResult) -> None:
    shared = (first.config.window, first.config.risk_free_rate)
    mine = (result.config.window, result.config.risk_free_rate)
    if mine != shared:
        raise ExportError(
            f"{path} ran over another window or r than "
            f"{first.manifest.symbol}/{first.manifest.run_id}; re-run every result together"
        )


def _symbol(symbol: str, runs: Sequence[_Loaded], extras: Sequence[str],
            wheels: Sequence[_LoadedWheel]) -> IndexSymbol:  # fmt: skip
    mine = sorted((r for r in runs if r.result.manifest.symbol == symbol),
                  key=lambda r: r.result.manifest.run_id)  # fmt: skip
    wheel = sorted((w for w in wheels if w.result.manifest.symbol == symbol),
                   key=lambda w: w.result.manifest.run_id)  # fmt: skip
    cash = {r.result.starting_cash for r in mine}
    if len(cash) > 1:
        raise ExportError(f"{symbol}'s runs started from different cash, "
                          f"{sorted(cash)}; re-run the symbol's results together")  # fmt: skip
    return IndexSymbol(symbol=symbol, starting_cash=next(iter(cash), None),
                       runs=tuple(_index_run(r) for r in mine),
                       wheel=tuple(_index_wheel(w) for w in wheel),
                       files=_files_in(symbol, extras))  # fmt: skip


def _index_run(run: _Loaded) -> IndexRun:
    manifest, strategy = run.result.manifest, run.result.config.strategy
    return IndexRun(
        run_id=manifest.run_id,
        strategy_id=manifest.strategy_id,
        name=strategy.name,
        detail=strategy.report.detail,
        sections=strategy.report.sections,
        path=run.path,
        data_source=manifest.data_source,
        config_hash=manifest.config_hash,
        git_sha=manifest.git_sha,
    )


def _index_wheel(run: _LoadedWheel) -> IndexWheelRun:
    manifest, wheel = run.result.manifest, run.result.config.wheel
    return IndexWheelRun(
        run_id=manifest.run_id,
        name=wheel.name,
        spread_capture=wheel.fill_model.spread_capture,
        starting_cash=run.result.starting_cash,
        path=run.path,
        data_source=manifest.data_source,
        config_hash=manifest.config_hash,
        git_sha=manifest.git_sha,
    )


def build_rules(runs: Sequence[_Loaded], families: Mapping[str, Family]) -> Rules:
    """One entry per run ID. Every symbol runs a run ID on one config, so one serves them all."""
    by_id: dict[str, RunResult] = {}
    for run in runs:
        seen = by_id.setdefault(run.result.manifest.run_id, run.result)
        if seen.manifest.config_hash != run.result.manifest.config_hash:
            raise ExportError(
                f"{run.path} ran {seen.manifest.run_id} on another config than "
                f"{seen.manifest.symbol}'s; re-run every result together"
            )
    return Rules(
        strategies=tuple(_strategy_rules(by_id[i], by_id, families) for i in sorted(by_id))
    )


_TABLES = {Family.ABLATION: "ablations", Family.FRICTION: "friction", Family.TIMING: "timing",
           Family.GRID: "grid"}  # fmt: skip


def families(results: Path, extras: Sequence[str]) -> dict[str, Family]:
    """Each variant's family, from the robustness tables that hold it, its reference's own row
    aside. Raises `ExportError` if two symbols' tables put one run in different families."""
    found: dict[str, Family] = {}
    for path in (p for p in extras if Path(p).stem == "robustness"):
        robustness = Robustness.model_validate_json((results / path).read_bytes())
        for family, table in _TABLES.items():
            for row in getattr(robustness, table):
                if row.run_id != row.reference and found.setdefault(row.run_id, family) != family:
                    raise ExportError(
                        f"{path} puts {row.run_id} in the {family} table, another symbol's in "
                        f"its {found[row.run_id]} table; re-run every result together"
                    )
    return found


def _strategy_rules(result: RunResult, by_id: Mapping[str, RunResult],
                    families: Mapping[str, Family]) -> StrategyRules:  # fmt: skip
    strategy, manifest = result.config.strategy, result.manifest
    base = by_id.get(manifest.strategy_id)
    if base is None:
        raise ExportError(
            f"{manifest.run_id} is exported without its strategy {manifest.strategy_id}, "
            "which its rule changes are shown against"
        )
    dumped = result.config.model_dump(mode="json")["strategy"]
    return StrategyRules(
        id=strategy.id,
        name=strategy.name,
        strategy_id=manifest.strategy_id,
        family=Family.STRATEGY if base is result else families.get(strategy.id),
        detail=strategy.report.detail,
        spread_capture=strategy.fill_model.spread_capture,
        fee_per_contract=strategy.fill_model.fee_per_contract.to_dollars(),
        rules=tuple(
            _rule(r, d["params"]) for r, d in zip(strategy.rules, dumped["rules"], strict=True)
        ),
        changes=() if base is result else rule_changes(base.config.strategy.rules, strategy.rules),
    )


def _rule(rule: Rule, params: Mapping[str, float | int | str]) -> RuleOut:
    text = rule.text()
    return RuleOut(id=str(rule.id), name=rule.name, kind=rule.kind, params=dict(params),
                   shown=rule.shown_params(), title=text.title, summary=text.summary,
                   condition=text.condition, action=text.action,
                   rationale=text.rationale)  # fmt: skip


def rule_changes(base: Sequence[Rule], variant: Sequence[Rule]) -> tuple[RuleChange, ...]:
    theirs, mine = {r.id: r for r in base}, {r.id: r for r in variant}
    changes: list[RuleChange] = []
    for rule_id in SPEC_RULE_IDS:
        change = _change(theirs.get(rule_id), mine.get(rule_id))
        if change:
            changes.append(RuleChange(rule_id=str(rule_id), change=change))
    return tuple(changes)


def _change(base: Rule | None, variant: Rule | None) -> str:
    if base is None or variant is None:
        return "" if base is variant else ("added" if base is None else "removed")
    if base.kind != variant.kind:
        return "replaced"
    if base.params != variant.params:
        return "params"
    return "" if base == variant else "text"


# ---- files --------------------------------------------------------------------------------------


def _runs(results: Path) -> list[_Loaded]:
    """Every PMCC run file (`verify` has passed them)."""
    return [
        _Loaded(p.relative_to(results).as_posix(), RunResult.model_validate_json(p.read_bytes()))
        for p in sorted(results.glob("*/*.json"))
        if kind_of(p.relative_to(results)) is RunResult
    ]


def _wheels(results: Path) -> list[_LoadedWheel]:
    """Every wheel run file (`verify` has passed them)."""
    return [
        _LoadedWheel(
            p.relative_to(results).as_posix(), WheelResult.model_validate_json(p.read_bytes())
        )
        for p in sorted(results.glob("*/*.json"))
        if kind_of(p.relative_to(results)) is WheelResult
    ]


def _extras(results: Path) -> list[str]:
    """The analytics files present, by their path relative to `results`."""
    found = [*results.glob(f"{UNIVERSE_DIR}/*.json"),
             *(p for p in results.glob("*/*.json") if p.stem in SYMBOL_FILES)]  # fmt: skip
    return sorted(p.relative_to(results).as_posix() for p in found)


def check_export_dir(out: Path) -> None:
    """Raises `ExportError` unless `out` is missing, empty, or holds nothing but files an export
    writes, so an export can clear it whole: a misdirected `--out` never deletes anything else."""
    if out.exists() and not out.is_dir():
        raise ExportError(f"{out} is a file, not an export directory")
    if not out.is_dir():
        return
    foreign = [p.relative_to(out).as_posix() for p in sorted(out.rglob("*"))
               if not p.is_dir() and not _exported(p.relative_to(out))]  # fmt: skip
    if foreign:
        shown = ", ".join(foreign[:3]) + (
            f" and {len(foreign) - 3} more" if len(foreign) > 3 else ""
        )
        raise ExportError(f"{out} holds files pmcc export doesn't write ({shown}); not touching it")


def _exported(relative: Path) -> bool:
    """A path an export writes: index.json, rules.json, live.json, a schema, or a results
    file."""
    parts = relative.parts
    if parts in ((INDEX,), (RULES,), (LIVE,), (THESIS,), (CORP,)):
        return True
    if len(parts) == 2 and parts[0] == SCHEMA_DIR:
        return parts[1].endswith(".schema.json")
    return kind_of(relative) is not None


def _clear(out: Path) -> None:
    """Empty `out` for a fresh export (after `check_export_dir`)."""
    check_export_dir(out)
    if out.is_dir():
        shutil.rmtree(out)
    out.mkdir(parents=True)


def _copy(results: Path, out: Path) -> int:
    """Every results file, the wheel's included (W4-01)."""
    copied = 0
    for path in sorted(results.glob("*/*.json")):
        target = out / path.relative_to(results)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        copied += 1
    return copied


def _problems(problems: Sequence[Problem]) -> str:
    return "results fail verification:\n" + "\n".join(f"  {p}" for p in problems)
