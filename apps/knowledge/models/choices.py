"""Enumerations and status helpers shared by knowledge models."""

from enum import Enum

from django.db import models


class KnowledgeType(models.IntegerChoices):
    BASE = 0, "通用类型"
    WEB = 1, "web站点类型"
    LARK = 2, "飞书类型"
    YUQUE = 3, "语雀类型"
    WORKFLOW = 4, "工作流类型"


class TaskType(Enum):
    # 向量
    EMBEDDING = 1
    # 生成问题
    GENERATE_PROBLEM = 2
    # 同步
    SYNC = 3
    # 分词索引
    TOKENIZE = 4


class State(Enum):
    # 等待
    PENDING = "0"
    # 执行中
    STARTED = "1"
    # 成功
    SUCCESS = "2"
    # 失败
    FAILURE = "3"
    # 取消任务
    REVOKE = "4"
    # 取消成功
    REVOKED = "5"
    # 忽略
    IGNORED = "n"


class KnowledgeScope(models.TextChoices):
    SHARED = "SHARED", "共享"
    WORKSPACE = "WORKSPACE", "工作空间可用"


class HitHandlingMethod(models.TextChoices):
    optimization = "optimization", "模型优化"
    directly_return = "directly_return", "直接返回"


class ContentOrigin(models.TextChoices):
    MANUAL = "manual", "手工创建"
    SYNCED = "synced", "外部同步"


class DocumentResourceType(models.TextChoices):
    DOCUMENT = "document", "文档"
    IMAGE = "image", "图片"


class LocalState(models.TextChoices):
    CLEAN = "clean", "未修改"
    MODIFIED = "modified", "本地已修改"
    DELETED = "deleted", "本地已删除"


class SyncState(models.TextChoices):
    ACTIVE = "active", "正常"
    REMOTE_DELETED = "remote_deleted", "远端已删除"
    CONFLICT = "conflict", "同步冲突"


class KnowledgeSyncType(models.TextChoices):
    INCREMENTAL = "incremental", "增量同步"
    REPLACE = "replace", "替换同步"
    COMPLETE = "complete", "完整同步"


class KnowledgeSyncStatus(models.TextChoices):
    RUNNING = "running", "同步中"
    SUCCESS = "success", "同步成功"
    FAILURE = "failure", "同步失败"
    SKIPPED = "skipped", "已跳过"


class KnowledgeSyncTrigger(models.TextChoices):
    MANUAL = "manual", "手动同步"
    SCHEDULED = "scheduled", "定时同步"


class AssetProcessStatus(models.TextChoices):
    PENDING = "pending", "待处理"
    SUCCESS = "success", "处理成功"
    FAILURE = "failure", "处理失败"
    SKIPPED = "skipped", "未启用"


class Status:
    type_cls = TaskType
    state_cls = State

    def __init__(self, status: str = None):
        self.task_status = {}
        status_list = list(status[::-1] if status is not None else "")
        for _type in self.type_cls:
            index = _type.value - 1
            _state = self.state_cls(status_list[index] if len(status_list) > index else "n")
            self.task_status[_type] = _state

    @staticmethod
    def of(status: str):
        return Status(status)

    def __str__(self):
        result = []
        for _type in sorted(self.type_cls, key=lambda item: item.value, reverse=True):
            result.insert(len(self.type_cls) - _type.value, self.task_status[_type].value)
        return "".join(result)

    def __setitem__(self, key, value):
        self.task_status[key] = value

    def __getitem__(self, item):
        return self.task_status[item]

    def update_status(self, task_type: TaskType, state: State):
        self.task_status[task_type] = state


def default_status_meta():
    return {"state_time": {}}


def default_external_service():
    return {"enabled": False}


def get_default_status():
    return Status("").__str__()
