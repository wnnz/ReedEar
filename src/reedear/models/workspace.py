"""Song-centric project workspace management, discovery, and library storage migration."""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from reedear.models.project import save_project_file
from reedear.models.score import (
    TICKS_PER_QUARTER,
    Measure,
    ScoreDocument,
    ScoreNote,
    bar_total_ticks,
    beat_ticks_for_unit,
)

PROJECT_FILENAME = "project.reedear.json"
_INVALID_DIR_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass(frozen=True)
class ProjectSummary:
    """Lightweight metadata card entry for a song project in the Score Library."""

    title: str
    project_file: Path
    project_dir: Path
    key_signature: str
    time_signature: str
    bpm: float
    measure_count: int
    harmonica_preset: str
    updated_at: str
    mtime: float
    is_managed_folder: bool


def _sanitize_folder_name(title: str) -> str:
    cleaned = _INVALID_DIR_CHARS.sub("_", title.strip()).strip(". ")
    return (cleaned[:64] if cleaned else "Untitled_Song").strip() or "Untitled_Song"


def _allocate_project_dir(projects_dir: Path, title: str) -> Path:
    base = _sanitize_folder_name(title)
    candidate = projects_dir / base
    if not candidate.exists():
        return candidate
    suffix = 2
    while (projects_dir / f"{base}_{suffix}").exists():
        suffix += 1
    return projects_dir / f"{base}_{suffix}"


def create_blank_score(
    title: str,
    harmonica_preset: str = "chromatic_12",
    notation_mode: str = "movable_do",
    key_signature: str = "C",
    beats_per_bar: int = 4,
    beat_unit: int = 4,
    bpm: float = 96.0,
    bars: int = 8,
) -> ScoreDocument:
    """Create a clean starter ScoreDocument pre-populated with beat-aligned rests."""
    bar_t = bar_total_ticks(beats_per_bar, beat_unit)
    step_t = TICKS_PER_QUARTER if beat_unit == 4 else beat_ticks_for_unit(beat_unit)
    measures: list[Measure] = []
    for m_idx in range(max(1, bars)):
        rests = [
            ScoreNote(midi_pitch=None, degree=0, start_tick=st, duration_ticks=step_t)
            for st in range(0, bar_t, step_t)
        ]
        measures.append(Measure(number=m_idx + 1, total_ticks=bar_t, notes=rests))
    return ScoreDocument(
        title=title,
        key_signature=key_signature,
        notation_mode=notation_mode,
        beats_per_bar=beats_per_bar,
        beat_unit=beat_unit,
        bpm=bpm,
        harmonica_preset=harmonica_preset,
        measures=measures,
    )


def create_song_project(
    projects_dir: Path,
    title: str,
    media_source: str | Path | None = None,
    initial_doc: ScoreDocument | None = None,
    harmonica_preset: str = "chromatic_12",
    notation_mode: str = "movable_do",
) -> tuple[Path, str]:
    """Create a dedicated song project folder (<projects_dir>/<song>/project.reedear.json)."""
    projects_dir.mkdir(parents=True, exist_ok=True)
    clean_title = title.strip() or "未命名曲谱"
    proj_dir = _allocate_project_dir(projects_dir, clean_title)
    proj_dir.mkdir(parents=True, exist_ok=True)
    (proj_dir / "exports").mkdir(exist_ok=True)

    managed_media = ""
    if media_source:
        src = Path(media_source)
        if src.exists() and src.is_file():
            media_dir = proj_dir / "media"
            media_dir.mkdir(exist_ok=True)
            dst = media_dir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            managed_media = str(dst.resolve())

    doc = initial_doc or create_blank_score(clean_title, harmonica_preset, notation_mode)
    doc.title = clean_title
    doc.harmonica_preset = harmonica_preset
    doc.notation_mode = notation_mode
    if managed_media:
        doc.audio_path = managed_media

    proj_file = save_project_file(proj_dir / PROJECT_FILENAME, doc, [], {})
    return proj_file.resolve(), managed_media


def _read_project_summary(proj_file: Path, projects_dir: Path) -> ProjectSummary | None:
    try:
        stat = proj_file.stat()
        raw = json.loads(proj_file.read_text(encoding="utf-8"))
        sc = raw.get("score", raw)
        fallback_name = (
            proj_file.parent.name
            if proj_file.name == PROJECT_FILENAME
            else proj_file.name.replace(".reedear.json", "")
        )
        title = str(sc.get("title") or fallback_name).strip() or fallback_name
        bpb = int(sc.get("beats_per_bar", 4))
        bu = int(sc.get("beat_unit", 4))
        is_folder = (
            proj_file.name == PROJECT_FILENAME
            and proj_file.parent.parent.resolve() == projects_dir.resolve()
        )
        ts_str = dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
        return ProjectSummary(
            title=title,
            project_file=proj_file.resolve(),
            project_dir=proj_file.parent.resolve(),
            key_signature=str(sc.get("key_signature", "C")),
            time_signature=f"{bpb}/{bu}",
            bpm=float(sc.get("bpm", 96.0)),
            measure_count=len(sc.get("measures", [])),
            harmonica_preset=str(sc.get("harmonica_preset", "chromatic_12")),
            updated_at=ts_str,
            mtime=stat.st_mtime,
            is_managed_folder=is_folder,
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def discover_projects(projects_dir: Path, recent_paths: list[str]) -> list[ProjectSummary]:
    """Scan projects_dir and recent_paths for all valid song projects sorted newest-first."""
    projects_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[Path] = []
    candidates.extend(projects_dir.glob(f"*/{PROJECT_FILENAME}"))
    for flat in projects_dir.glob("*.reedear.json"):
        if flat.name != "_autosave_draft.reedear.json":
            candidates.append(flat)
    for rec in recent_paths:
        rp = Path(rec)
        if rp.exists() and rp.is_file() and rp.name != "_autosave_draft.reedear.json":
            candidates.append(rp)

    seen: set[Path] = set()
    summaries: list[ProjectSummary] = []
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if summary := _read_project_summary(resolved, projects_dir):
            summaries.append(summary)
    return sorted(summaries, key=lambda s: s.mtime, reverse=True)


def delete_song_project(project_file: Path, projects_dir: Path) -> None:
    """Delete a managed project folder (or standalone .reedear.json file) from disk."""
    resolved = project_file.resolve()
    if (
        resolved.name == PROJECT_FILENAME
        and resolved.parent.parent.resolve() == projects_dir.resolve()
    ):
        shutil.rmtree(resolved.parent, ignore_errors=True)
    else:
        resolved.unlink(missing_ok=True)


def _rewrite_relocated_json(json_file: Path, old_root: Path, new_root: Path) -> None:
    try:
        payload = json.loads(json_file.read_text(encoding="utf-8"))
        score = payload.get("score")
        if isinstance(score, dict) and score.get("audio_path"):
            ap = Path(str(score["audio_path"]))
            if ap.is_absolute() and ap.is_relative_to(old_root):
                score["audio_path"] = str((new_root / ap.relative_to(old_root)).resolve())
                json_file.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
                )
    except (OSError, json.JSONDecodeError, ValueError):
        return


def migrate_projects_storage(
    old_dir: Path,
    new_dir: Path,
    recent_paths: list[str],
) -> tuple[int, list[str]]:
    """Migrate all song projects from old_dir to new_dir and rewrite recent/audio paths."""
    old_root = old_dir.resolve()
    new_root = new_dir.resolve()
    if old_root == new_root:
        return 0, list(recent_paths)
    if old_root in new_root.parents:
        raise ValueError("Target directory cannot be inside the current library directory")

    new_root.mkdir(parents=True, exist_ok=True)
    moved_count = 0
    path_map: dict[Path, Path] = {}

    if old_root.exists():
        for entry in list(old_root.iterdir()):
            is_proj_dir = entry.is_dir() and (entry / PROJECT_FILENAME).exists()
            is_proj_json = entry.is_file() and entry.name.endswith(".reedear.json")
            if not (is_proj_dir or is_proj_json):
                continue
            dst = new_root / entry.name
            if dst.exists():
                dst = _allocate_project_dir(new_root, entry.stem)
                if is_proj_json:
                    dst = dst.with_name(f"{dst.name}.reedear.json")
            shutil.move(str(entry), str(dst))
            if is_proj_dir:
                old_jf = (entry / PROJECT_FILENAME).resolve()
                new_jf = (dst / PROJECT_FILENAME).resolve()
                _rewrite_relocated_json(new_jf, old_root, new_root)
                path_map[old_jf] = new_jf
            else:
                _rewrite_relocated_json(dst.resolve(), old_root, new_root)
                path_map[entry.resolve()] = dst.resolve()
            if entry.name != "_autosave_draft.reedear.json":
                moved_count += 1

    updated_recents: list[str] = []
    for p_str in recent_paths:
        rp = Path(p_str).resolve()
        if rp in path_map:
            updated_recents.append(str(path_map[rp]))
        elif rp.is_relative_to(old_root):
            updated_recents.append(str((new_root / rp.relative_to(old_root)).resolve()))
        else:
            updated_recents.append(p_str)
    return moved_count, updated_recents
