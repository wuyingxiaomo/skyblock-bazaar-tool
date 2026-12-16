"""Download and safely install the latest NEU Craft and Forge item data."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import time
import zipfile

import requests


NEU_REPO = "NotEnoughUpdates/NotEnoughUpdates-REPO"
COMMITS_URL = f"https://api.github.com/repos/{NEU_REPO}/commits"
ARCHIVE_URL = f"https://codeload.github.com/{NEU_REPO}/zip/{{commit}}"
HEADERS = {"User-Agent": "SkyBlock-Bazaar-Recipe-Updater"}
VERSION_FILE = Path("craft_recipe") / "neu_version.json"
MINIMUM_ITEM_COUNT = 1000
RECIPE_DIRS = ("craft_recipe", "forge_recipe")
STAGE_NAME = re.compile(r"\.recipe_update_[a-z0-9_]{8}")


@contextmanager
def _update_lock(root):
    """Keep other windows from cleaning a live download. OS releases on exit."""
    if os.name == "nt":
        import msvcrt
        # The lock file disappears automatically even if the process is killed.
        fd = os.open(root / ".recipe_update.lock", os.O_RDWR | os.O_CREAT | os.O_TEMPORARY)
    else:
        import fcntl
        fd = os.open(root, os.O_RDONLY)
    try:
        try:
            if os.name == "nt":
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_NB | fcntl.LOCK_EX)
        except OSError as exc:
            raise RuntimeError("另一个窗口正在更新配方，请稍后再试。") from exc
        yield
    finally:
        os.close(fd)


def _latest_commit():
    """Ignore README/constant-only changes and pin the archive to the checked revision."""
    with requests.get(
        COMMITS_URL, params={"sha": "master", "path": "items", "per_page": 1},
        headers=HEADERS, timeout=(6, 15),
    ) as response:
        response.raise_for_status()
        entries = response.json()
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise ValueError("GitHub 未返回配方版本")
    commit = entries[0].get("sha")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("GitHub 返回的配方版本无效")
    return commit


def _snapshot(root, commit):
    """Hash file names and contents, ignoring line endings changed by Git on Windows."""
    digest = hashlib.sha256()
    counts = {}
    for directory, field in (("craft_recipe/items", "craft_items"), ("forge_recipe", "forge_items")):
        files = sorted((root / directory).glob("*.json"), key=lambda p: p.name)
        counts[field] = len(files)
        for path in files:
            digest.update(f"{directory}/{path.name}\0".encode("utf-8"))
            digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return {"commit": commit, "sha256": digest.hexdigest(), **counts}


def _is_forge_item(item_data):
    recipes = item_data.get("recipes")
    return isinstance(recipes, list) and any(
        isinstance(recipe, dict) and str(recipe.get("type", "")).lower() == "forge"
        for recipe in recipes
    )


def _install_directories(resource_dir, staged_root):
    """The final rename commits BOTH replacements, never just one of them."""
    pending = staged_root / "pending"
    pending.mkdir()
    for name in RECIPE_DIRS:
        destination = resource_dir / name
        if destination.exists():
            os.replace(destination, pending / name)
        else:
            (pending / (name + ".absent")).touch()
        os.replace(staged_root / "payload" / name, destination)
    os.replace(pending, staged_root / "retired")


def _restore_previous(root, stage, backup):
    """Idempotent rollback: keep the only good copy if a rename is blocked."""
    for name in reversed(RECIPE_DIRS):
        old = backup / name
        if not old.exists() and not (backup / (name + ".absent")).is_file():
            continue
        destination = root / name
        incoming = stage / "payload" / name
        if destination.exists():
            if incoming.exists():
                raise OSError(f"存在冲突的配方副本，已保留备份：{backup}")
            os.replace(destination, incoming)
        if old.exists():
            os.replace(old, destination)


def _remove_stage(root, stage):
    if stage.parent != root or not STAGE_NAME.fullmatch(stage.name) or stage.resolve() != stage:
        raise ValueError(f"更新临时目录异常：{stage}")
    for delay in (0, 0.15, 0.5, 1):
        time.sleep(delay)
        try:
            shutil.rmtree(stage)
            return
        except OSError:
            if not stage.exists():
                return
    raise OSError(f"更新临时文件被占用，下次启动或检查配方时将重试：{stage.name}")


def _finish_stage(root, stage):
    pending = stage / "pending"
    if pending.is_dir():
        _restore_previous(root, stage, pending)
        os.replace(pending, stage / "retired")
    # Earlier releases used "backup" both during a swap and after it.
    legacy = stage / "backup"
    if legacy.is_dir() and any(
        (stage / "payload" / name).exists() or not (root / name).is_dir()
        for name in RECIPE_DIRS
    ):
        _restore_previous(root, stage, legacy)
    _remove_stage(root, stage)


def _managed_stage(root, path):
    """Recognize only our staging layout; don't follow links or touch user folders."""
    if (path.parent != root or not STAGE_NAME.fullmatch(path.name)
            or not path.is_dir() or path.resolve() != path):
        return False
    for entry in path.iterdir():
        if entry.resolve() != entry:
            return False
        if entry.name == "neu_repo.zip" and entry.is_file():
            continue
        if entry.name not in {"payload", "pending", "retired", "backup"} or not entry.is_dir():
            return False
        for child in entry.iterdir():
            if child.resolve() != child:
                return False
            if child.name in RECIPE_DIRS and child.is_dir():
                continue
            if (entry.name not in {"pending", "retired"} or not child.is_file()
                    or child.name not in {name + ".absent" for name in RECIPE_DIRS}):
                return False
    return True


def _cleanup_abandoned(root):
    for stage in root.glob(".recipe_update_*"):
        if _managed_stage(root, stage):
            _finish_stage(root, stage)


def cleanup_recipe_updates(resource_dir):
    """Local startup maintenance, without contacting GitHub."""
    root = Path(resource_dir).resolve()
    if any(root.glob(".recipe_update_*")):
        with _update_lock(root):
            _cleanup_abandoned(root)


def update_neu_recipes(resource_dir, progress_callback=None, *, allow_repair=False):
    """Check the latest NEU item revision before downloading any archive.

    Enchant's manually curated recipe folder is never changed. The destination
    is the PyInstaller resource directory, which is ``bazaar/_internal`` in the
    directory build.
    """
    resource_dir = Path(resource_dir).resolve()
    if not resource_dir.is_dir():
        raise FileNotFoundError(f"找不到程序资源目录：{resource_dir}")

    def report(message):
        if progress_callback:
            progress_callback(message)

    with _update_lock(resource_dir):
        _cleanup_abandoned(resource_dir)
        return _update_locked(resource_dir, report, allow_repair)


def _update_locked(resource_dir, report, allow_repair):
    report("正在检查 GitHub 配方版本…")
    commit = _latest_commit()
    try:
        version = json.loads((resource_dir / VERSION_FILE).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        version = None

    installed = version.get("commit") if isinstance(version, dict) else None
    verified = False
    if isinstance(installed, str) and re.fullmatch(r"[0-9a-f]{40}", installed):
        report("正在核对本地 Craft / Forge 配方…")
        current = _snapshot(resource_dir, installed)
        verified = (
            current == version and current["craft_items"] >= MINIMUM_ITEM_COUNT
            and current["forge_items"] > 0
        )
        if verified and installed == commit:
            return {"state": "current", **current}
    if not verified and not allow_repair:
        return {"state": "unverified"}

    staged_root = Path(tempfile.mkdtemp(prefix=".recipe_update_", dir=resource_dir))
    archive_path = staged_root / "neu_repo.zip"
    payload_root = staged_root / "payload"
    craft_root = payload_root / "craft_recipe" / "items"
    forge_root = payload_root / "forge_recipe"
    try:
        craft_root.mkdir(parents=True)
        forge_root.mkdir(parents=True)
        report("正在从 GitHub 下载 NEU 配方数据…")
        with requests.get(
            ARCHIVE_URL.format(commit=commit),
            headers=HEADERS,
            stream=True,
            timeout=(20, 90),
        ) as response:
            response.raise_for_status()
            total_size = int(response.headers.get("Content-Length", 0) or 0)
            downloaded = 0
            with archive_path.open("wb") as archive_file:
                for chunk in response.iter_content(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    archive_file.write(chunk)
                    downloaded += len(chunk)
                    if total_size:
                        report(
                            "正在下载 NEU 配方数据："
                            f"{downloaded / 1048576:.1f}/{total_size / 1048576:.1f} MB"
                        )

        report("正在检查并整理 Craft / Forge 配方…")
        craft_count = 0
        forge_count = 0
        seen_names = set()
        with zipfile.ZipFile(archive_path) as archive:
            if archive.comment and archive.comment != commit.encode("ascii"):
                raise ValueError("下载的压缩包与检查到的配方版本不一致")
            item_files = []
            for entry in archive.infolist():
                path = PurePosixPath(entry.filename)
                if (
                    not entry.is_dir()
                    and path.suffix.lower() == ".json"
                    and len(path.parts) >= 2
                    and path.parts[-2] == "items"
                ):
                    item_files.append(entry)

            if len(item_files) < MINIMUM_ITEM_COUNT:
                raise ValueError(
                    f"NEU 压缩包中的物品数据不完整（只找到 {len(item_files)} 个 JSON）"
                )

            for index, entry in enumerate(item_files, 1):
                filename = PurePosixPath(entry.filename).name
                if "\\" in filename or ":" in filename or Path(filename).name != filename:
                    raise ValueError(f"NEU 物品文件名无效：{filename}")
                if filename.casefold() in seen_names:
                    raise ValueError(f"NEU 压缩包中存在重复物品文件：{filename}")
                seen_names.add(filename.casefold())
                item_data = json.loads(archive.read(entry).decode("utf-8-sig"))
                if not isinstance(item_data, dict):
                    raise ValueError(f"物品数据格式无效：{filename}")
                if not item_data.get("internalname"):
                    raise ValueError(f"物品数据缺少 internalname：{filename}")

                destination = forge_root if _is_forge_item(item_data) else craft_root
                (destination / filename).write_text(
                    json.dumps(item_data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                if destination == forge_root:
                    forge_count += 1
                else:
                    craft_count += 1
                if index % 500 == 0:
                    report(f"正在整理 NEU 物品数据：{index}/{len(item_files)}")

        if craft_count < MINIMUM_ITEM_COUNT or forge_count == 0:
            raise ValueError(
                "NEU 配方数据校验失败："
                f"Craft {craft_count} 个，Forge {forge_count} 个"
            )

        version = _snapshot(payload_root, commit)
        (payload_root / VERSION_FILE).write_text(
            json.dumps(version, indent=2) + "\n", encoding="utf-8"
        )
        report("正在安装更新后的配方…")
        _install_directories(resource_dir, staged_root)
    finally:
        _finish_stage(resource_dir, staged_root)
    report(f"配方已更新：Craft {craft_count} 个物品，Forge {forge_count} 个物品")
    return {"state": "updated", **version}
