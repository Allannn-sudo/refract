"""按目标清单的 kc_sites 字段加载机型内核补丁地址表（与 xnu_sites 同模式）。"""
import importlib


def load(ctx, name):
    return getattr(importlib.import_module(ctx.t["kc_sites"]), name)
