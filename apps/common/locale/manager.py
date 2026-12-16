# apps/common/locale_manager.py
"""
语言包管理器
负责外置语言包的部署、编译和管理
"""

import json
import os
import re
import shutil
import subprocess
import zipfile

from common.utils.logger import maxkb_logger as logger

LOCALE_NAME_PATTERN = re.compile(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{1,8})*")
MAX_LOCALE_FILE_SIZE = 5 * 1024 * 1024


def is_valid_locale_name(name) -> bool:
    return bool(
        isinstance(name, str) and name and len(name) <= 64 and LOCALE_NAME_PATTERN.fullmatch(name)
    )


class LocaleManager:
    """语言包管理器"""

    def __init__(self, external_locale_path: str = None):
        """
        初始化语言包管理器

        Args:
            external_locale_path: 外置语言包路径，默认从配置读取
        """
        from maxkb.const import CONFIG, PROJECT_DIR

        self.PROJECT_DIR = PROJECT_DIR
        self.external_locale_path = external_locale_path or CONFIG.get(
            "EXTERNAL_LOCALE_PATH", "/opt/maxkb/local/locales"
        )

        # 目录路径
        self.internal_locales_dir = os.path.join(self.PROJECT_DIR, "apps", "locales")
        self.static_locales_dirs = [
            os.path.join(self.PROJECT_DIR, "apps", "static", "admin", "locales"),
            os.path.join(self.PROJECT_DIR, "apps", "static", "chat", "locales"),
        ]

    def deploy_all(self) -> bool:
        """
        部署所有外置语言包

        Returns:
            bool: 是否成功部署
        """
        if not self.external_locale_path or not os.path.exists(self.external_locale_path):
            logger.debug(f"External locale path not found: {self.external_locale_path}")
            return False

        # 确保目录存在
        os.makedirs(self.internal_locales_dir, exist_ok=True)
        for static_dir in self.static_locales_dirs:
            os.makedirs(static_dir, exist_ok=True)

        logger.info(f"Scanning external locales from: {self.external_locale_path}")

        deployed_count = 0
        for item in sorted(os.listdir(self.external_locale_path)):
            if item.startswith("."):
                continue

            item_path = os.path.join(self.external_locale_path, item)
            archive_name = item[:-4] if item.endswith(".zip") else item
            if not is_valid_locale_name(archive_name):
                logger.warning(f"Skip invalid locale package name: {item}")
                continue

            try:
                if item.endswith(".zip"):
                    if self._deploy_zip(item_path, item):
                        deployed_count += 1
                elif os.path.isdir(item_path):
                    if self._deploy_folder(item_path, item):
                        deployed_count += 1

                # 每个语言包部署后更新索引
                self._write_static_index()

            except Exception as e:
                logger.error(f"Failed to deploy locale {item}: {str(e)}", exc_info=True)
                continue

        logger.info(f"External locale deployment completed. Deployed {deployed_count} locales.")
        return deployed_count > 0

    @staticmethod
    def _read_zip_member(zip_ref, name, max_size=None):
        if max_size is None:
            max_size = MAX_LOCALE_FILE_SIZE
        info = zip_ref.getinfo(name)
        if info.file_size > max_size:
            raise ValueError(f"Locale file {name} exceeds maximum size of {max_size} bytes")
        with zip_ref.open(info) as file_obj:
            data = file_obj.read(max_size + 1)
        if len(data) > max_size:
            raise ValueError(f"Locale file {name} exceeds maximum size of {max_size} bytes")
        return data

    @staticmethod
    def _read_local_file(path, max_size=None):
        if max_size is None:
            max_size = MAX_LOCALE_FILE_SIZE
        if os.path.getsize(path) > max_size:
            raise ValueError(f"Locale file {path} exceeds maximum size of {max_size} bytes")
        with open(path, "rb") as file_obj:
            data = file_obj.read(max_size + 1)
        if len(data) > max_size:
            raise ValueError(f"Locale file {path} exceeds maximum size of {max_size} bytes")
        return data

    def _deploy_zip(self, zip_path: str, zip_name: str) -> bool:
        """部署 ZIP 格式的语言包"""
        lang_code = zip_name[:-4].replace("-", "_")
        logger.info(f"Processing zip locale: {zip_name}")

        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            file_list = zip_ref.namelist()
            po_files = [f for f in file_list if f.endswith(".po")]
            json_files = [f for f in file_list if f.endswith(".json")]

            if not po_files or not json_files:
                logger.warning(f"Zip {zip_name} missing required files (.po and .json)")
                return False

            po_content = self._read_zip_member(zip_ref, po_files[0])
            json_content = self._read_zip_member(zip_ref, json_files[0])

            return self._deploy_files(lang_code, po_content=po_content, json_content=json_content)

    def _deploy_folder(self, folder_path: str, folder_name: str) -> bool:
        """部署文件夹格式的语言包"""
        lang_code = folder_name.replace("-", "_")
        logger.info(f"Processing folder locale: {folder_name}")

        po_file = None
        json_file = None

        for root, dirs, files in os.walk(folder_path):
            dirs.sort()
            for file in sorted(files):
                if file.endswith(".po") and po_file is None:
                    po_file = os.path.join(root, file)
                elif file.endswith(".json") and json_file is None:
                    json_file = os.path.join(root, file)
            if po_file and json_file:
                break

        if not po_file or not json_file:
            logger.warning(f"Folder {folder_name} missing required files (.po and .json)")
            return False

        return self._deploy_files(lang_code, po_src=po_file, json_src=json_file)

    @staticmethod
    def _parse_json_content(json_content):
        if json_content is None:
            return None
        try:
            data = json.loads(json_content.decode("utf-8") if isinstance(json_content, bytes) else json_content)
        except (TypeError, ValueError, UnicodeDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        lang = data.get("lang")
        if not isinstance(lang, str) or not lang.strip():
            return None
        return data

    def _deploy_files(self, lang_code: str, po_content=None, json_content=None, po_src=None, json_src=None) -> bool:
        """
        部署单个语言包的文件

        Returns:
            bool: 是否成功部署
        """
        if json_content is None and json_src and os.path.isfile(json_src):
            json_content = self._read_local_file(json_src)
        if self._parse_json_content(json_content) is None:
            logger.warning(f"Skip locale {lang_code}: invalid JSON locale resource")
            return False
        if po_content is None and po_src:
            po_content = self._read_local_file(po_src)

        po_changed = False

        # 部署 PO 文件
        lang_dir = os.path.join(self.internal_locales_dir, lang_code)
        lc_messages_dir = os.path.join(lang_dir, "LC_MESSAGES")
        os.makedirs(lc_messages_dir, exist_ok=True)

        po_dest = os.path.join(lc_messages_dir, "django.po")

        if po_content is not None:
            old_content = None
            if os.path.exists(po_dest):
                with open(po_dest, "rb") as f:
                    old_content = f.read()
            if old_content != po_content:
                with open(po_dest, "wb") as f:
                    f.write(po_content)
                po_changed = True

        # 如果 PO 文件变化，编译 MO 文件
        if po_changed:
            self._compile_po_to_mo(po_dest)
            self._reload_django_mo(lang_code)
            logger.info(f"Compiled MO file for {lang_code}")

        # 部署 JSON 文件
        json_deployed = self._deploy_json_files(lang_code, json_content=json_content)

        return bool(po_changed or json_deployed)

    def _deploy_json_files(self, lang_code: str, json_content=None, json_src=None) -> bool:
        """部署 JSON 文件到静态目录（只写入 admin，然后复制到 chat）"""
        file_name = f"{lang_code.replace('_', '-')}.json"

        if json_content is None and json_src and os.path.isfile(json_src):
            json_content = self._read_local_file(json_src)

        if self._parse_json_content(json_content) is None:
            logger.warning(f"Skip JSON deploy for {lang_code}: no valid source")
            return False

        # 只写入 admin 目录
        admin_static_dir = self.static_locales_dirs[0]
        os.makedirs(admin_static_dir, exist_ok=True)
        static_json_dest = os.path.join(admin_static_dir, file_name)

        with open(static_json_dest, "wb") as f:
            f.write(json_content)
        logger.info(f"Deployed JSON file to: {static_json_dest}")
        return True

    def _write_static_index(self):
        """生成静态目录的 index.json 并同步到 chat 目录"""
        admin_static_dir = self.static_locales_dirs[0]

        if not os.path.exists(admin_static_dir):
            return

        json_files = sorted(f for f in os.listdir(admin_static_dir) if f.endswith(".json") and f != "index.json")

        # 为 admin 目录生成 index.json
        index_file = os.path.join(admin_static_dir, "index.json")
        with open(index_file, "w", encoding="utf-8") as f:
            json.dump(
                {"locales": [f[:-5] for f in json_files]},
                f,
                ensure_ascii=False,
                indent=2,
            )
        logger.info(f"Updated locale index file: {index_file}")

        # 将 admin 目录的所有文件复制到 chat 目录
        chat_static_dir = self.static_locales_dirs[1]
        os.makedirs(chat_static_dir, exist_ok=True)

        for filename in os.listdir(admin_static_dir):
            src_file = os.path.join(admin_static_dir, filename)
            dst_file = os.path.join(chat_static_dir, filename)
            if os.path.isfile(src_file):
                shutil.copy2(src_file, dst_file)

        logger.info("Copied all locale files from admin to chat directory")

    @staticmethod
    def _compile_po_to_mo(po_file: str):
        """编译 PO 文件为 MO 文件"""
        mo_file = po_file[:-3] + ".mo"
        os.makedirs(os.path.dirname(mo_file), exist_ok=True)

        try:
            subprocess.run(["msgfmt", po_file, "-o", mo_file], check=True)
        except FileNotFoundError:
            import polib

            po = polib.pofile(po_file)
            po.save_as_mofile(mo_file)
            logger.info(f"Compiled {po_file} to {mo_file} using polib")

    @staticmethod
    def _reload_django_mo(lang_code: str = None):
        """重新加载 Django 翻译"""
        import gettext
        from django.apps import apps
        from django.utils import translation
        from django.utils.translation import trans_real

        gettext._translations.clear()

        if lang_code:
            trans_real._translations.pop(lang_code, None)
        else:
            trans_real._translations.clear()

        trans_real._default = None

        if not apps.ready:
            return

        try:
            translation.deactivate_all()
            translation.activate(lang_code)
        except Exception:
            translation.deactivate_all()


# 单例实例
_locale_manager = None


def get_locale_manager() -> LocaleManager:
    """获取语言包管理器单例"""
    global _locale_manager
    if _locale_manager is None:
        _locale_manager = LocaleManager()
    return _locale_manager


def deploy_external_locales():
    """便捷函数：部署外置语言包"""
    return get_locale_manager().deploy_all()
