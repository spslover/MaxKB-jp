# coding=utf-8
"""Runtime environment bootstrap shared by WSGI entrypoints."""

import os

from maxkb.const import CONFIG


def configure_runtime_environment():
    if not os.environ.get("TIKTOKEN_CACHE_DIR"):
        os.environ["TIKTOKEN_CACHE_DIR"] = CONFIG.get_tiktoken_cache_dir()


def post_handler():
    from common import event
    from common.database_model_manage.database_model_manage import DatabaseModelManage
    from common.init import init_template

    event.run()
    DatabaseModelManage.init()
    init_template.run()
