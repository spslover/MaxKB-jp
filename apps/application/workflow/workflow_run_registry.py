# coding=utf-8
"""
@project: MaxKB
@file： workflow_run_registry.py
@desc： 工作流运行注册表：进程内保存 WorkflowManage 实例，Redis/缓存保存跨实例运行索引，
        取消信号通过消息总线广播到实际运行所在实例。
"""

import threading
from enum import Enum

from django.core.cache import cache

from application.workflow import run_owner
from common.bus import emit, on
from common.utils.logger import maxkb_logger

RUN_REGISTRY_TTL = 24 * 3600
_RECORD_KEY = "workflow:registry:record:{record_id}"
_CHAT_KEY = "workflow:registry:chat:{chat_id}"
_ALL_RECORDS_KEY = "workflow:registry:records"
_fallback_lock = threading.Lock()


class CancelResult(Enum):
    """取消操作结果"""

    CANCELLED = "CANCELLED"
    NOT_FOUND = "NOT_FOUND"
    FAILED = "FAILED"


class _SharedRunIndex:
    """跨实例运行索引。优先使用 django-redis 原生集合，缓存不可用时降级为 cache JSON。"""

    @staticmethod
    def _redis():
        try:
            from django_redis import get_redis_connection

            client = get_redis_connection("default")
            if hasattr(client, "sadd") and hasattr(client, "smembers"):
                return client
        except Exception:
            return None
        return None

    @staticmethod
    def _decode(value):
        return value.decode("utf-8") if isinstance(value, (bytes, bytearray)) else str(value)

    @classmethod
    def add(cls, record_id: str, chat_id: str = None) -> None:
        try:
            client = cls._redis()
            if client is not None:
                pipe = client.pipeline()
                pipe.set(_RECORD_KEY.format(record_id=record_id), chat_id or "", ex=RUN_REGISTRY_TTL)
                pipe.sadd(_ALL_RECORDS_KEY, record_id)
                pipe.expire(_ALL_RECORDS_KEY, RUN_REGISTRY_TTL)
                if chat_id:
                    chat_key = _CHAT_KEY.format(chat_id=chat_id)
                    pipe.sadd(chat_key, record_id)
                    pipe.expire(chat_key, RUN_REGISTRY_TTL)
                pipe.execute()
                return
            cache.set(_RECORD_KEY.format(record_id=record_id), chat_id or "", timeout=RUN_REGISTRY_TTL)
            with _fallback_lock:
                records = set(cache.get(_ALL_RECORDS_KEY) or [])
                records.add(record_id)
                cache.set(_ALL_RECORDS_KEY, sorted(records), timeout=RUN_REGISTRY_TTL)
                if chat_id:
                    chat_key = _CHAT_KEY.format(chat_id=chat_id)
                    chat_records = set(cache.get(chat_key) or [])
                    chat_records.add(record_id)
                    cache.set(chat_key, sorted(chat_records), timeout=RUN_REGISTRY_TTL)
        except Exception as e:
            maxkb_logger.warning(f"Workflow shared index add failed [{record_id}]: {e}")

    @classmethod
    def remove(cls, record_id: str, chat_id: str = None) -> None:
        try:
            if chat_id is None:
                chat_id = cls.get_chat_id(record_id)
            client = cls._redis()
            if client is not None:
                pipe = client.pipeline()
                pipe.delete(_RECORD_KEY.format(record_id=record_id))
                pipe.srem(_ALL_RECORDS_KEY, record_id)
                if chat_id:
                    pipe.srem(_CHAT_KEY.format(chat_id=chat_id), record_id)
                pipe.execute()
                return
            cache.delete(_RECORD_KEY.format(record_id=record_id))
            with _fallback_lock:
                records = set(cache.get(_ALL_RECORDS_KEY) or [])
                records.discard(record_id)
                if records:
                    cache.set(_ALL_RECORDS_KEY, sorted(records), timeout=RUN_REGISTRY_TTL)
                else:
                    cache.delete(_ALL_RECORDS_KEY)
                if chat_id:
                    chat_key = _CHAT_KEY.format(chat_id=chat_id)
                    chat_records = set(cache.get(chat_key) or [])
                    chat_records.discard(record_id)
                    if chat_records:
                        cache.set(chat_key, sorted(chat_records), timeout=RUN_REGISTRY_TTL)
                    else:
                        cache.delete(chat_key)
        except Exception as e:
            maxkb_logger.warning(f"Workflow shared index remove failed [{record_id}]: {e}")

    @classmethod
    def get_chat_id(cls, record_id: str):
        client = cls._redis()
        if client is not None:
            value = client.get(_RECORD_KEY.format(record_id=record_id))
            return cls._decode(value) if value is not None else None
        return cache.get(_RECORD_KEY.format(record_id=record_id))

    @classmethod
    def records_for_chat(cls, chat_id: str) -> list:
        client = cls._redis()
        if client is not None:
            return sorted(cls._decode(v) for v in client.smembers(_CHAT_KEY.format(chat_id=chat_id)))
        return sorted(cache.get(_CHAT_KEY.format(chat_id=chat_id)) or [])

    @classmethod
    def all_records(cls) -> list:
        client = cls._redis()
        if client is not None:
            return sorted(cls._decode(v) for v in client.smembers(_ALL_RECORDS_KEY))
        return sorted(cache.get(_ALL_RECORDS_KEY) or [])

    @classmethod
    def has_record(cls, record_id: str) -> bool:
        client = cls._redis()
        if client is not None:
            return bool(client.exists(_RECORD_KEY.format(record_id=record_id)))
        return cache.get(_RECORD_KEY.format(record_id=record_id)) is not None

    @classmethod
    def active_records(cls, record_ids) -> list:
        active = []
        for record_id in record_ids:
            if not cls.has_record(record_id):
                continue
            if run_owner.owner_alive(record_id):
                active.append(record_id)
            else:
                cls.remove(record_id)
        return sorted(set(active))


class WorkflowRunRegistry:
    _lock = threading.Lock()
    _running = {}  # {chat_record_id: WorkflowManage} 本进程运行实例
    _chat_to_records = {}  # {chat_id: set[chat_record_id]} 本进程索引

    @classmethod
    def register(cls, chat_record_id: str, chat_id: str, workflow_manage) -> None:
        """
        注册一个正在运行的工作流实例
        @param chat_record_id: 聊天记录ID
        @param chat_id: 聊天ID
        @param workflow_manage: WorkflowManage 实例
        """
        if not chat_record_id or not workflow_manage:
            return
        record_id = str(chat_record_id)
        chat_id = str(chat_id) if chat_id else None
        with cls._lock:
            cls._running[record_id] = workflow_manage
            if chat_id:
                if chat_id not in cls._chat_to_records:
                    cls._chat_to_records[chat_id] = set()
                cls._chat_to_records[chat_id].add(record_id)
            total = len(cls._running)
        try:
            _SharedRunIndex.add(record_id, chat_id)
        except Exception as e:
            maxkb_logger.warning(f"Workflow shared index register failed [{record_id}]: {e}")
        maxkb_logger.debug(f"Workflow registered: {chat_record_id}, total running: {total}")

    @classmethod
    def unregister(cls, chat_record_id: str, chat_id: str = None) -> None:
        """
        注销一个工作流实例（无论成功/失败/取消都应调用）
        @param chat_record_id: 聊天记录ID
        @param chat_id: 聊天ID
        """
        if not chat_record_id:
            return
        record_id = str(chat_record_id)
        chat_id = str(chat_id) if chat_id else None
        with cls._lock:
            removed = cls._running.pop(record_id, None)
            if chat_id and chat_id in cls._chat_to_records:
                cls._chat_to_records[chat_id].discard(record_id)
                if not cls._chat_to_records[chat_id]:
                    del cls._chat_to_records[chat_id]
            total = len(cls._running)
        try:
            _SharedRunIndex.remove(record_id, chat_id)
        except Exception as e:
            maxkb_logger.warning(f"Workflow shared index unregister failed [{record_id}]: {e}")
        if removed is not None:
            maxkb_logger.debug(f"Workflow unregistered: {chat_record_id}, total running: {total}")

    @classmethod
    def _cancel_local_by_chat_id(cls, chat_id: str):
        if not chat_id:
            return 0, 0
        with cls._lock:
            record_ids = list(cls._chat_to_records.get(str(chat_id), set()))
        if not record_ids:
            maxkb_logger.info(f"Cancel requested but no running workflow found for chat: {chat_id}")
            return 0, 0
        cancelled_count = 0
        failed_count = 0
        for record_id in record_ids:
            with cls._lock:
                wm = cls._running.get(record_id)
            if wm:
                try:
                    wm.cancel()
                    cancelled_count += 1
                    maxkb_logger.info(f"Cancel signal sent to workflow: {record_id}")
                except Exception as e:
                    failed_count += 1
                    maxkb_logger.error(f"Failed to cancel workflow: {record_id}, error: {e}")
        return cancelled_count, failed_count

    @classmethod
    def _cancel_local_by_record_id(cls, chat_record_id: str) -> CancelResult:
        if not chat_record_id:
            return CancelResult.NOT_FOUND
        with cls._lock:
            wm = cls._running.get(str(chat_record_id))
        if wm is None:
            maxkb_logger.info(f"Cancel requested but workflow not found (may already finished): {chat_record_id}")
            return CancelResult.NOT_FOUND
        try:
            wm.cancel()
            maxkb_logger.info(f"Cancel signal sent to workflow: {chat_record_id}")
            return CancelResult.CANCELLED
        except Exception as e:
            maxkb_logger.error(f"Failed to cancel workflow: {chat_record_id}, error: {e}")
            return CancelResult.FAILED

    @classmethod
    def cancel_by_chat_id(cls, chat_id: str) -> CancelResult:
        """
        取消某个聊天下所有运行中的工作流（本地直接取消，并通过消息总线通知其它实例）
        @param chat_id: 聊天ID
        @return: CancelResult
        """
        if not chat_id:
            return CancelResult.NOT_FOUND
        chat_id = str(chat_id)
        cancelled_count, failed_count = cls._cancel_local_by_chat_id(chat_id)
        try:
            shared_records = _SharedRunIndex.active_records(_SharedRunIndex.records_for_chat(chat_id))
        except Exception as e:
            maxkb_logger.error(f"Cancel by chat failed to read shared workflow index [{chat_id}]: {e}")
            if cancelled_count > 0 or failed_count > 0:
                emit("cancel_chat", {"chat_id": chat_id, "origin": run_owner.owner_id()})
                return CancelResult.CANCELLED if cancelled_count > 0 else CancelResult.FAILED
            return CancelResult.FAILED
        if cancelled_count > 0 or failed_count > 0:
            emit("cancel_chat", {"chat_id": chat_id, "origin": run_owner.owner_id()})
            return CancelResult.CANCELLED if cancelled_count > 0 else CancelResult.FAILED
        if not shared_records:
            return CancelResult.NOT_FOUND
        broadcast_ok = emit("cancel_chat", {"chat_id": chat_id, "origin": run_owner.owner_id()})
        return CancelResult.CANCELLED if broadcast_ok else CancelResult.FAILED

    @classmethod
    def cancel_by_record_id(cls, chat_record_id: str) -> CancelResult:
        """
        取消某个特定的工作流（本地直接取消，否则通过消息总线转发到运行所在实例）
        @param chat_record_id: 聊天记录ID
        @return: CancelResult
        """
        if not chat_record_id:
            return CancelResult.NOT_FOUND
        record_id = str(chat_record_id)
        local_result = cls._cancel_local_by_record_id(record_id)
        if local_result != CancelResult.NOT_FOUND:
            return local_result
        try:
            active_records = _SharedRunIndex.active_records([record_id])
        except Exception as e:
            maxkb_logger.error(f"Cancel by record failed to read shared workflow index [{record_id}]: {e}")
            return CancelResult.FAILED
        if not active_records:
            return CancelResult.NOT_FOUND
        broadcast_ok = emit("cancel_record", {"chat_record_id": record_id, "origin": run_owner.owner_id()})
        return CancelResult.CANCELLED if broadcast_ok else CancelResult.FAILED

    @classmethod
    def get(cls, chat_record_id: str):
        """
        获取本进程内正在运行的工作流实例
        @param chat_record_id: 聊天记录ID
        @return: WorkflowManage 实例或 None
        """
        if not chat_record_id:
            return None
        return cls._running.get(str(chat_record_id))

    @classmethod
    def is_running(cls, chat_record_id: str) -> bool:
        """
        检查工作流是否正在运行（含其它实例）
        @param chat_record_id: 聊天记录ID
        @return: 是否正在运行
        """
        if chat_record_id is None:
            return False
        record_id = str(chat_record_id)
        with cls._lock:
            if record_id in cls._running:
                return True
        try:
            return bool(_SharedRunIndex.active_records([record_id]))
        except Exception as e:
            maxkb_logger.error(f"Failed to read shared workflow index for record [{record_id}], assuming running: {e}")
            return True

    @classmethod
    def is_chat_running(cls, chat_id: str) -> bool:
        """
        检查某个聊天是否有正在运行的工作流（含其它实例）
        @param chat_id: 聊天ID
        @return: 是否有正在运行的工作流
        """
        if not chat_id:
            return False
        chat_id = str(chat_id)
        with cls._lock:
            if chat_id in cls._chat_to_records and len(cls._chat_to_records[chat_id]) > 0:
                return True
        try:
            return bool(_SharedRunIndex.active_records(_SharedRunIndex.records_for_chat(chat_id)))
        except Exception as e:
            maxkb_logger.error(f"Failed to read shared workflow index for chat [{chat_id}], assuming running: {e}")
            return True

    @classmethod
    def running_count(cls) -> int:
        """
        获取正在运行的工作流数量（含其它实例）
        @return: 数量
        """
        return len(cls.running_ids())

    @classmethod
    def running_ids(cls) -> list:
        """
        获取所有正在运行的工作流ID列表（含其它实例）
        @return: ID列表
        """
        with cls._lock:
            local_ids = set(cls._running.keys())
        try:
            shared_ids = set(_SharedRunIndex.active_records(_SharedRunIndex.all_records()))
        except Exception as e:
            maxkb_logger.error(f"Failed to read shared workflow index: {e}")
            raise
        return sorted(local_ids | shared_ids)


def _is_self_origin(args) -> bool:
    origin = (args or {}).get("origin")
    return bool(origin) and origin == run_owner.owner_id()


def _handle_cancel_chat(args):
    if _is_self_origin(args):
        return None
    return WorkflowRunRegistry._cancel_local_by_chat_id((args or {}).get("chat_id"))


def _handle_cancel_record(args):
    if _is_self_origin(args):
        return None
    return WorkflowRunRegistry._cancel_local_by_record_id((args or {}).get("chat_record_id"))


on("cancel_chat", _handle_cancel_chat)
on("cancel_record", _handle_cancel_record)
