"""Portable application data initialization and non-destructive legacy migration."""
import json
import os
import shutil
import tempfile
from pathlib import Path

from .paths import app_data_root, atomic_write_bytes, is_link, is_link_stat
from .storage import MANAGED, file_entries


def read_config(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('配置文件格式无效，请保留原文件并检查。')
    return value


def canonical_directory(path):
    """Accept Windows short-name aliases, but never traverse actual reparse points."""
    path = Path(os.path.abspath(path))
    # Inspect existing components BEFORE resolving: resolve() also follows
    # junctions/symlinks, whereas an ordinary 8.3 alias is not a reparse point.
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if is_link_stat(info):
            raise ValueError('数据目录包含外部链接，无法安全迁移。')
    return path.resolve()


def copy_tree(source, target):
    """Copy only regular files in the explicitly selected application directory."""
    source = canonical_directory(source)
    if not source.exists():
        return
    if not source.is_dir():
        raise ValueError('旧数据目录包含链接，无法安全迁移。')
    target.mkdir(parents=True, exist_ok=True)
    for path, _ in file_entries(source, lambda: None):
        destination = target / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)


def relocate(config, mappings):
    """Rebase only known application paths, not the original WeChat source."""
    def moved(value):
        if not isinstance(value, str) or not value:
            return value
        path = Path(value)
        if not path.is_absolute():
            return value
        # Persisted paths from older versions can use short aliases too.
        # Keep lexical matching for a moved directory that no longer exists.
        candidates = [path]
        try:
            resolved = path.resolve()
            if resolved != path:
                candidates.append(resolved)
        except (OSError, RuntimeError):
            pass
        for source, destination in mappings:
            for candidate in candidates:
                if candidate.is_relative_to(source):
                    return str(destination / candidate.relative_to(source))
        return value

    lib = config.get('library')
    if isinstance(lib, dict):
        for field in ('root', 'assets_root', 'storage_root'):
            if field in lib:
                lib[field] = moved(lib[field])
    tasks = config.get('tasks')
    for task in tasks if isinstance(tasks, list) else ():
        if not isinstance(task, dict):
            continue
        if 'folder' in task:
            task['folder'] = moved(task['folder'])
        files = task.get('files')
        for item in files if isinstance(files, list) else ():
            if isinstance(item, dict) and 'path' in item:
                item['path'] = moved(item['path'])


def normalize(config, root, mappings=()):
    relocate(config, mappings)
    config['portable_root'] = str(root)
    config['storage_dir'] = str(root)
    config['storage_history'] = []
    config['export_dir'] = str(root / 'exports')
    return config


def prepare_portable(root, legacy_root=None):
    """Initialize beside the executable; never delete or write legacy data."""
    root = canonical_directory(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    config_path = root / 'config.json'
    if config_path.is_file():
        if is_link(config_path):
            raise ValueError('便携配置文件不能是外部链接。')
        config = read_config(config_path)
        old_root = config.get('portable_root')
        mappings = [(Path(old_root), root)] if isinstance(old_root, str) and Path(old_root).is_absolute() else []
        before = json.dumps(config, ensure_ascii=False, sort_keys=True)
        normalize(config, root, mappings)
        if json.dumps(config, ensure_ascii=False, sort_keys=True) != before:
            atomic_write_bytes(config_path, json.dumps(config, ensure_ascii=False, indent=2).encode('utf-8'))
        return root
    if root.exists() and any(root.iterdir()):
        raise ValueError('Data 目录已有内容但缺少 config.json，请先检查备份，避免覆盖。')

    legacy = canonical_directory(legacy_root if legacy_root is not None else app_data_root())
    config = {}
    mappings = []
    with tempfile.TemporaryDirectory(prefix='.moect-data-', dir=root.parent) as temporary:
        staging = Path(temporary) / 'Data'
        staging.mkdir()
        legacy_config = legacy / 'config.json'
        if legacy_config.is_file() and legacy != root:
            if is_link(legacy_config):
                raise ValueError('旧配置目录包含链接，无法安全迁移。')
            config = read_config(legacy_config)
            cache = canonical_directory(config.get('storage_dir') or legacy)
            if cache != legacy:
                marker = cache / '.moect-storage.json'
                if (not marker.is_file() or is_link(marker) or
                        read_config(marker).get('owner') != config.get('storage_id') or
                        not config.get('storage_id')):
                    raise ValueError('旧缓存目录不可用或归属无法验证，请先恢复原缓存位置。')
            if cache == root or root.is_relative_to(cache):
                raise ValueError('新旧缓存目录重叠，请将程序放到独立目录。')
            for name in MANAGED:
                copy_tree(cache / name, staging / name)
                mappings.append((cache / name, root / name))
            # Only the application's own default export directory is migrated.
            # A custom folder may contain unrelated files; leave it untouched.
            raw_export = Path(config.get('export_dir') or Path.home() / 'Documents' / 'Moect' / 'exports').absolute()
            defaults = {(Path.home() / 'Documents' / name / 'exports').resolve() for name in ('Moect', 'WeChatExporter')}
            if raw_export.resolve() in defaults:
                old_export = canonical_directory(raw_export)
                if old_export == root or root.is_relative_to(old_export):
                    raise ValueError('新旧导出目录重叠，请将程序放到独立目录。')
                copy_tree(old_export, staging / 'exports')
                mappings.append((old_export, root / 'exports'))
            # Only the known storage root itself maps to Data; arbitrary
            # custom export paths underneath an old cache root stay external.
            lib = config.get('library')
            if isinstance(lib, dict) and lib.get('storage_root'):
                lib['storage_root'] = str(root)
            config['portable_migrated_from'] = str(legacy)
        normalize(config, root, mappings)
        (staging / 'exports').mkdir(exist_ok=True)
        atomic_write_bytes(staging / 'config.json', json.dumps(config, ensure_ascii=False, indent=2).encode('utf-8'))
        if root.exists():
            root.rmdir()  # succeeds only if it is still empty
        staging.rename(root)
    return root
