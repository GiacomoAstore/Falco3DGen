"""
Garbage collection, TTL expiration, empty-directory pruning, and LRU disk-quota
enforcement for temporary workspace storage (`tmp/` and `/tmp/gradio`).
"""
from __future__ import annotations

import contextlib
import os
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

DEFAULT_TMP_MAX_AGE_SEC = int(os.environ.get("FALCO_TMP_MAX_AGE_SEC", "1800"))
DEFAULT_TMP_MAX_MB = float(os.environ.get("FALCO_TMP_MAX_MB", "1024"))
DEFAULT_TMP_GC_INTERVAL_SEC = int(os.environ.get("FALCO_TMP_GC_INTERVAL_SEC", "300"))
DEFAULT_TMP_PROTECT_RECENT_SEC = int(os.environ.get("FALCO_TMP_PROTECT_RECENT_SEC", "180"))


def _normalize_prefixes(paths: Optional[Iterable[str]]) -> Tuple[str, ...]:
    if not paths:
        return ()
    out: List[str] = []
    for p in paths:
        if p:
            out.append(os.path.realpath(str(p)))
    return tuple(out)


def _is_protected(path_str: str, protected_prefixes: Tuple[str, ...]) -> bool:
    if not protected_prefixes:
        return False
    real_p = os.path.realpath(path_str)
    for prefix in protected_prefixes:
        if real_p == prefix or real_p.startswith(prefix + os.sep):
            return True
    return False


class ActivePathRegistry:
    """Thread-safe registry of temporary paths currently used by active jobs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: Dict[str, int] = {}

    @contextlib.contextmanager
    def track(self, *paths: Optional[str]):
        normalized = [os.path.realpath(str(p)) for p in paths if p]
        if normalized:
            with self._lock:
                for p in normalized:
                    self._counts[p] = self._counts.get(p, 0) + 1
        try:
            yield
        finally:
            if normalized:
                with self._lock:
                    for p in normalized:
                        cnt = self._counts.get(p, 0) - 1
                        if cnt <= 0:
                            self._counts.pop(p, None)
                        else:
                            self._counts[p] = cnt

    def snapshot(self) -> Set[str]:
        with self._lock:
            return set(self._counts.keys())


def prune_empty_dirs(
    root_dir: str,
    keep_dirs: Optional[Iterable[str]] = None,
    protected_prefixes: Optional[Iterable[str]] = None,
) -> int:
    """Bottom-up removal of empty subdirectories under `root_dir`."""
    if not root_dir or not os.path.isdir(root_dir):
        return 0
    real_root = os.path.realpath(root_dir)
    keep_set = {os.path.realpath(str(d)) for d in (keep_dirs or ()) if d}
    prot = _normalize_prefixes(protected_prefixes)
    removed = 0
    try:
        for cur_root, dirs, _ in os.walk(real_root, topdown=False):
            for dname in dirs:
                dp = os.path.realpath(os.path.join(cur_root, dname))
                if dp == real_root or dp in keep_set or _is_protected(dp, prot):
                    continue
                try:
                    if not os.listdir(dp):
                        os.rmdir(dp)
                        removed += 1
                except OSError:
                    pass
    except OSError:
        pass
    return removed


def _sweep_ttl_dir(
    target_dir: str,
    max_age_sec: int,
    now: float,
    protected_prefixes: Tuple[str, ...],
    keep_dirs: Optional[Iterable[str]] = None,
) -> Tuple[int, int]:
    """Delete files older than `max_age_sec` inside `target_dir` and prune empty subdirs."""
    if not target_dir or not os.path.isdir(target_dir) or max_age_sec <= 0:
        return 0, 0
    deleted = 0
    freed = 0
    try:
        for cur_root, _, files in os.walk(target_dir, topdown=False):
            for fname in files:
                fp = os.path.join(cur_root, fname)
                if _is_protected(fp, protected_prefixes):
                    continue
                try:
                    st = os.stat(fp)
                    if (now - st.st_mtime) >= max_age_sec:
                        sz = int(st.st_size)
                        os.remove(fp)
                        freed += sz
                        deleted += 1
                except OSError:
                    pass
    except OSError:
        pass
    prune_empty_dirs(target_dir, keep_dirs=keep_dirs, protected_prefixes=protected_prefixes)
    return deleted, freed


def enforce_tmp_retention(
    tmp_dir: str,
    max_age_sec: int = DEFAULT_TMP_MAX_AGE_SEC,
    max_mb: float = DEFAULT_TMP_MAX_MB,
    protect_recent_sec: int = DEFAULT_TMP_PROTECT_RECENT_SEC,
    extra_dirs: Optional[Sequence[str]] = None,
    protected_prefixes: Optional[Iterable[str]] = None,
    keep_dirs: Optional[Iterable[str]] = None,
    target_ratio: float = 0.85,
    now: Optional[float] = None,
) -> Dict[str, object]:
    """
    Enforce TTL expiration + LRU disk quota on `tmp_dir` (and TTL on `extra_dirs`).
    Active paths and recently modified files (< `protect_recent_sec`) are preserved during LRU eviction.
    """
    now_ts = float(now if now is not None else time.time())
    prot = _normalize_prefixes(protected_prefixes)

    ttl_deleted = 0
    freed_bytes = 0

    d, f = _sweep_ttl_dir(
        tmp_dir,
        max_age_sec=int(max_age_sec),
        now=now_ts,
        protected_prefixes=prot,
        keep_dirs=keep_dirs,
    )
    ttl_deleted += d
    freed_bytes += f

    for ed in (extra_dirs or ()):
        if ed and os.path.realpath(ed) != os.path.realpath(tmp_dir) and os.path.isdir(ed):
            d2, f2 = _sweep_ttl_dir(
                ed,
                max_age_sec=int(max_age_sec),
                now=now_ts,
                protected_prefixes=prot,
                keep_dirs=None,
            )
            ttl_deleted += d2
            freed_bytes += f2

    # Collect remaining files in tmp_dir for LRU disk quota enforcement
    entries: List[Tuple[float, str, int, bool]] = []
    total_bytes = 0
    if tmp_dir and os.path.isdir(tmp_dir):
        try:
            for cur_root, _, files in os.walk(tmp_dir):
                for fname in files:
                    fp = os.path.join(cur_root, fname)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    sz = int(st.st_size)
                    total_bytes += sz
                    is_prot = _is_protected(fp, prot) or (
                        protect_recent_sec > 0 and (now_ts - st.st_mtime) < protect_recent_sec
                    )
                    entries.append((float(st.st_mtime), fp, sz, is_prot))
        except OSError:
            pass

    quota_deleted = 0
    quota_bytes = int(float(max_mb) * 1024 * 1024) if max_mb and max_mb > 0 else 0
    if quota_bytes > 0 and total_bytes > quota_bytes:
        target_bytes = int(quota_bytes * max(0.1, min(float(target_ratio), 1.0)))
        evictable = sorted((e for e in entries if not e[3]), key=lambda x: (x[0], x[1]))
        for _, fp, sz, _ in evictable:
            if total_bytes <= target_bytes:
                break
            try:
                os.remove(fp)
                total_bytes = max(0, total_bytes - sz)
                freed_bytes += sz
                quota_deleted += 1
            except OSError:
                pass
        prune_empty_dirs(tmp_dir, keep_dirs=keep_dirs, protected_prefixes=prot)

    return {
        "ttl_deleted_files": ttl_deleted,
        "quota_deleted_files": quota_deleted,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        "remaining_bytes": total_bytes,
        "remaining_mb": round(total_bytes / (1024 * 1024), 2),
        "quota_mb": round(float(max_mb), 2) if max_mb else 0.0,
        "quota_exceeded_protected": bool(quota_bytes > 0 and total_bytes > quota_bytes),
    }


def start_background_tmp_gc(
    tmp_dir: str,
    max_age_sec: int = DEFAULT_TMP_MAX_AGE_SEC,
    max_mb: float = DEFAULT_TMP_MAX_MB,
    interval_sec: int = DEFAULT_TMP_GC_INTERVAL_SEC,
    protect_recent_sec: int = DEFAULT_TMP_PROTECT_RECENT_SEC,
    extra_dirs: Optional[Sequence[str]] = None,
    get_protected: Optional[Callable[[], Iterable[str]]] = None,
    keep_dirs: Optional[Iterable[str]] = None,
    lock: Optional[threading.Lock] = None,
) -> threading.Thread:
    """
    Launch a daemon thread that performs an immediate startup sweep and then
    periodically enforces TTL + disk quota on `tmp_dir`.
    """

    def _run_sweep(recent_sec: int) -> None:
        prot = get_protected() if get_protected is not None else None
        if lock is not None:
            with lock:
                res = enforce_tmp_retention(
                    tmp_dir=tmp_dir,
                    max_age_sec=max_age_sec,
                    max_mb=max_mb,
                    protect_recent_sec=recent_sec,
                    extra_dirs=extra_dirs,
                    protected_prefixes=prot,
                    keep_dirs=keep_dirs,
                )
        else:
            res = enforce_tmp_retention(
                tmp_dir=tmp_dir,
                max_age_sec=max_age_sec,
                max_mb=max_mb,
                protect_recent_sec=recent_sec,
                extra_dirs=extra_dirs,
                protected_prefixes=prot,
                keep_dirs=keep_dirs,
            )
        if res["ttl_deleted_files"] or res["quota_deleted_files"]:
            print(
                f"[TmpGC] Reclaimed {res['freed_mb']} MB "
                f"(ttl={res['ttl_deleted_files']}, quota={res['quota_deleted_files']}, "
                f"remaining={res['remaining_mb']}/{res['quota_mb']} MB)"
            )

    def _loop() -> None:
        try:
            _run_sweep(min(int(protect_recent_sec), 60))
        except Exception as exc:
            print(f"[TmpGC] Startup sweep warning: {exc}")

        sleep_sec = max(int(interval_sec), 15)
        while True:
            time.sleep(sleep_sec)
            try:
                _run_sweep(int(protect_recent_sec))
            except Exception as exc:
                print(f"[TmpGC] Periodic sweep warning: {exc}")

    t = threading.Thread(target=_loop, name="falco3d-tmp-gc", daemon=True)
    t.start()
    return t

