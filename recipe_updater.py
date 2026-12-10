"""Download and safely install the latest NEU Craft and Forge item data."""

import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile

import requests


REPOSITORY_ARCHIVE_URL = (
    "https://codeload.github.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "zip/refs/heads/master"
)
MINIMUM_ITEM_COUNT = 1000


def _is_forge_item(item_data):
    recipes = item_data.get("recipes")
    return isinstance(recipes, list) and any(
        isinstance(recipe, dict) and str(recipe.get("type", "")).lower() == "forge"
        for recipe in recipes
    )


def _install_directories(resource_dir, staged_root):
    names = ("craft_recipe", "forge_recipe")
    backup_root = staged_root / "backup"
    backup_root.mkdir()
    moved_old = []
    installed = []
    try:
        for name in names:
            destination = resource_dir / name
            if destination.exists():
                os.replace(destination, backup_root / name)
                moved_old.append(name)
            os.replace(staged_root / "payload" / name, destination)
            installed.append(name)
    except Exception:
        for name in reversed(installed):
            destination = resource_dir / name
            if destination.exists():
                shutil.rmtree(destination, ignore_errors=True)
        for name in reversed(moved_old):
            backup = backup_root / name
            if backup.exists():
                os.replace(backup, resource_dir / name)
        raise


def update_neu_recipes(resource_dir, progress_callback=None):
    """Fetch the NEU master archive and replace Craft/Forge recipe resources.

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

    staged_root = Path(tempfile.mkdtemp(prefix=".recipe_update_", dir=resource_dir))
    archive_path = staged_root / "neu_repo.zip"
    payload_root = staged_root / "payload"
    craft_root = payload_root / "craft_recipe" / "items"
    forge_root = payload_root / "forge_recipe"
    craft_root.mkdir(parents=True)
    forge_root.mkdir(parents=True)

    try:
        report("正在从 GitHub 下载 NEU 配方数据…")
        with requests.get(
            REPOSITORY_ARCHIVE_URL,
            headers={"User-Agent": "Skyblock-Bazaar-Recipe-Updater"},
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
                if filename in seen_names:
                    raise ValueError(f"NEU 压缩包中存在重复物品文件：{filename}")
                seen_names.add(filename)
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

        report("正在安装更新后的配方…")
        _install_directories(resource_dir, staged_root)
        report(f"配方已更新：Craft {craft_count} 个物品，Forge {forge_count} 个物品")
        return {"craft_items": craft_count, "forge_items": forge_count}
    finally:
        shutil.rmtree(staged_root, ignore_errors=True)
