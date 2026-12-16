# coding=utf-8
"""
@project: maxkb
@Author：虎
@file： tokenizer_manage_config.py
@date：2024/4/28 10:17
@desc:
"""

import os

from maxkb.const import CONFIG


class MKTokenizer:
    def __init__(self, tokenizer):
        self.tokenizer = tokenizer

    def encode(self, text):
        return self.tokenizer.encode(text).ids


class TokenizerManage:
    tokenizer = None

    @staticmethod
    def get_tokenizer():
        if TokenizerManage.tokenizer is None:
            from tokenizers import Tokenizer

            model_path = CONFIG.get_tokenizer_model_path()
            with open(os.path.join(model_path, "refs", "main"), encoding="utf-8") as f:
                snapshot = f.read().strip()
            TokenizerManage.tokenizer = Tokenizer.from_file(
                os.path.join(model_path, "snapshots", snapshot, "tokenizer.json")
            )
        return MKTokenizer(TokenizerManage.tokenizer)
