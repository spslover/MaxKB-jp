# coding=utf-8
"""
@project: MaxKB
@Author:  虎虎虎
@file:    thread_pool.py
@date:    2026/10/20
@desc:    线程层"业务完成 vs 取消"并发等待工具
"""

from django.db import close_old_connections


def await_complete_or_cancel(done_event, cancel_event, on_cancel):
    """
    等待"业务完成(done_event)"与"取消信号(cancel_event)"任一先到。
    不使用线程池执行器阻塞等待，避免每次成功调用都遗留一个等待线程。
    :param done_event: 完成事件
    :param cancel_event: 中断事件
    :param on_cancel: 对应的取消函数
    :return: 是否取消
    """
    while True:
        if cancel_event.is_set():
            on_cancel()
            return True
        if done_event.is_set():
            return False
        cancel_event.wait(0.05)


def run_db_task(fn, *args, **kwargs):
    """在单线程写入器上执行 DB 任务;结束后归还该线程的 DB 连接,避免常驻连接老化/锁残留。"""
    try:
        return fn(*args, **kwargs)
    finally:
        close_old_connections()
