"""Shared helpers for creating song projects, opening OS folders, and migrating library storage."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QWidget

from reedear.config import ConfigStore
from reedear.engines.registry import build_engine_selector_options
from reedear.i18n import tr
from reedear.models.workspace import (
    create_song_project,
    migrate_projects_storage,
)
from reedear.theory.demo_catalog import build_demo_by_id
from reedear.ui.widgets import (
    AppConfirmDialog,
    AppFileDialog,
    AppNewProjectDialog,
    AppToast,
)


def open_folder_in_shell(folder: Path, parent: QWidget) -> None:
    """Open a local directory in Windows Explorer / Finder / xdg-open."""
    folder.mkdir(parents=True, exist_ok=True)
    target = str(folder)
    try:
        if sys.platform.startswith("win"):
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except OSError:
        AppToast.info(parent, target)


def prompt_new_song_project(
    parent: QWidget,
    store: ConfigStore,
) -> tuple[str, str, str] | None:
    """Run AppNewProjectDialog and return (project_file_str, media_to_transcribe, engine_id)."""
    cfg = store.config
    eng_opts = build_engine_selector_options(cfg.resolved_models_dir())
    dlg = AppNewProjectDialog(
        cfg.default_harmonica, cfg.default_engine, parent.window(), engine_options=eng_opts
    )
    if not dlg.exec():
        return None

    src_mode = dlg.source_mode()
    media_src = dlg.media_path()
    if src_mode == "media" and media_src and not Path(media_src).exists():
        AppToast.warning(parent, tr("toast.media_not_found", path=media_src))
        return None

    initial_doc = None
    if src_mode.startswith("demo_"):
        demo_id = src_mode.removeprefix("demo_")
        initial_doc = build_demo_by_id(demo_id, title_override=dlg.project_name())

    proj_file, managed_media = create_song_project(
        projects_dir=cfg.resolved_projects_dir(),
        title=dlg.project_name(),
        media_source=media_src if src_mode == "media" else None,
        initial_doc=initial_doc,
        harmonica_preset=dlg.harmonica_preset(),
        notation_mode=cfg.notation_mode,
    )
    cfg.add_recent_project(str(proj_file))
    store.save()
    return str(proj_file), managed_media, dlg.engine_id()


def prompt_change_and_migrate_library_dir(
    parent: QWidget,
    store: ConfigStore,
) -> Path | None:
    """Pick a new Score Library directory, migrate existing song projects, and update config."""
    old_dir = store.config.resolved_projects_dir()
    picked = AppFileDialog.pick_directory(parent, "library.dialog.pick_dir", str(old_dir))
    if not picked:
        return None
    new_dir = Path(picked).resolve()
    if new_dir == old_dir.resolve():
        return None

    confirm = AppConfirmDialog(
        title_text=tr("library.migrate.confirm_title"),
        body_text=tr("library.migrate.confirm_body", old=str(old_dir), new=str(new_dir)),
        confirm_text=tr("library.migrate.confirm_btn"),
        parent=parent.window(),
    )
    if not confirm.exec():
        return None

    try:
        moved, updated_recents = migrate_projects_storage(
            old_dir, new_dir, store.config.recent_projects
        )
        store.config.projects_dir = str(new_dir)
        store.config.recent_projects = updated_recents
        if updated_recents:
            store.config.last_project_path = updated_recents[0]
        store.save()
        AppToast.success(
            parent,
            tr("toast.library_migrated", path=str(new_dir), count=moved),
        )
        return new_dir
    except (OSError, ValueError) as exc:
        AppToast.error(parent, tr("toast.library_migrate_error", err=str(exc)))
        return None
