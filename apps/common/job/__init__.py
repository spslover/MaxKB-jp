# coding=utf-8
"""
@project: maxkb
@Author：虎
@file： __init__.py
@date：2024/3/14 11:54
@desc:
"""

from . import clean_chat_job, clean_debug_file_job, client_access_num_job, orphan_audit_job
from knowledge.services.knowledge_sync_schedule import restore_knowledge_sync_jobs


def run():
    # client_access_num_job.run()
    clean_chat_job.run()
    clean_debug_file_job.run()
    client_access_num_job.run()
    orphan_audit_job.run()
    restore_knowledge_sync_jobs()
