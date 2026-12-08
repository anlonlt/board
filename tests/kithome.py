"""P3.4b: the module a kit name lives in, for tests that patch names held in a list or a dict (a token rewrite cannot
see those): kit.py itself, or the kitcore module a piece of kit.py became (kit.FROM_PIECES)."""


def home(kit, name):
    for m in kit.FROM_PIECES.values():
        mod = getattr(kit, "_" + m)
        if name in vars(mod):
            return mod
    return kit
