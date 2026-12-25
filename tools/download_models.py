"""Download and verify SmartMed 2.0 ONNX models from Google Drive (with optional mirror fallback).

Usage:
  python tools/download_models.py                  # Download Stage 2 default models
  python tools/download_models.py --check          # Verify local models/ offline (exit 0/1)
  python tools/download_models.py --manifest       # Print machine-readable JSON manifest for AI/CI
  python tools/download_models.py --include-legacy # Also include Phase 1 pill_detector.onnx
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS_DIR = PROJECT_ROOT / "models"

GDRIVE_FOLDER_ID = "1rD8ZAa-BQxGztoBNEqMMTIM71oldHtDY"
GDRIVE_FOLDER_URL = f"https://drive.google.com/drive/folders/{GDRIVE_FOLDER_ID}"
GITHUB_RELEASE_BASE = "https://github.com/yulaing530-hue/Project-SmartMed/releases/download/models-v2.0"

MODEL_MANIFEST: dict[str, dict[str, Any]] = {
    "pill_detector_seg.onnx": {
        "size": 40556990,
        "sha256": "03e3ade4b66b2652694e5bfc602a7985e7c150b883882e375ca9e7df5e185cfb",
        "gdrive_id": "1KPi-U8CbiZDS85QUJdLE0wn-18iRwLet",
        "role": "YOLO11s-seg 藥丸實例分割偵測（Stage 2）",
        "default": True,
    },
    "pill_embedder.onnx": {
        "size": 88833928,
        "sha256": "1459f162edb8634d5454ceb4d7d0080f71c6c29b2bdae5b86b06738ff31c4494",
        "gdrive_id": "1IIxQoy9Hkpsahy7DQxKJCs4zdeL0XBbK",
        "role": "DINOv2-small LoRA 藥丸外觀特徵向量（Stage 2）",
        "default": True,
    },
    "pill_detector.onnx": {
        "size": 37928158,
        "sha256": "1d85cb80d760a8a125a24de94579e7f58f8daf6dd87804fe9bc7607c6cb627c4",
        "gdrive_id": "17QDPyGeZkxrKZ4jXeh3T8Rw0ak5jIky9",
        "role": "YOLO11s 框選偵測舊版備援（Phase 1）",
        "default": False,
    },
}


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def build_candidate_urls(filename: str, spec: dict[str, Any], base_url: str | None = None) -> list[str]:
    urls: list[str] = []
    if base_url:
        urls.append(f"{base_url.rstrip('/')}/{filename}")
    gdrive_id = spec.get("gdrive_id")
    if gdrive_id:
        urls.append(f"https://drive.usercontent.google.com/download?id={gdrive_id}&export=download&confirm=t")
    urls.append(f"{GITHUB_RELEASE_BASE}/{filename}")
    return urls


def get_manifest_payload(models_dir: Path = DEFAULT_MODELS_DIR) -> dict[str, Any]:
    files = []
    for name, spec in MODEL_MANIFEST.items():
        files.append(
            {
                "filename": name,
                "target_path": f"models/{name}",
                "size": spec["size"],
                "sha256": spec["sha256"],
                "gdrive_id": spec["gdrive_id"],
                "gdrive_url": f"https://drive.google.com/file/d/{spec['gdrive_id']}/view",
                "direct_urls": build_candidate_urls(name, spec),
                "role": spec["role"],
                "default": bool(spec["default"]),
            }
        )
    return {
        "gdrive_folder_id": GDRIVE_FOLDER_ID,
        "gdrive_folder_url": GDRIVE_FOLDER_URL,
        "models_dir": str(models_dir),
        "install_command": "python tools/download_models.py",
        "check_command": "python tools/download_models.py --check",
        "fallback_behavior": "缺少模型檔時系統仍可正常執行，會自動退回 OpenCV 備援偵測與停用向量比對。",
        "files": files,
    }


def select_targets(include_legacy: bool = False, only: str | None = None) -> list[str]:
    if only:
        names = [x.strip() for x in only.split(",") if x.strip()]
        unknown = [n for n in names if n not in MODEL_MANIFEST]
        if unknown:
            raise ValueError(f"未知的模型檔名：{', '.join(unknown)}")
        return names
    return [name for name, spec in MODEL_MANIFEST.items() if spec["default"] or include_legacy]


def verify_local_models(
    targets: list[str],
    models_dir: Path = DEFAULT_MODELS_DIR,
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for name in targets:
        spec = MODEL_MANIFEST[name]
        path = models_dir / name
        if not path.is_file():
            results[name] = {"ok": False, "status": "missing", "path": str(path)}
            continue
        actual_size = path.stat().st_size
        actual_sha = compute_sha256(path)
        if actual_sha != spec["sha256"]:
            results[name] = {
                "ok": False,
                "status": "sha256_mismatch",
                "path": str(path),
                "expected_sha256": spec["sha256"],
                "actual_sha256": actual_sha,
                "actual_size": actual_size,
            }
        else:
            results[name] = {
                "ok": True,
                "status": "ok",
                "path": str(path),
                "sha256": actual_sha,
                "size": actual_size,
            }
    return results


def _is_html_payload(first_chunk: bytes) -> bool:
    head = first_chunk[:256].lstrip().lower()
    return head.startswith(b"<!doctype") or head.startswith(b"<html")


def download_single_file(
    filename: str,
    spec: dict[str, Any],
    dest_dir: Path,
    *,
    base_url: str | None = None,
    timeout: float = 60.0,
) -> tuple[bool, str]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / filename
    tmp_path = dest_dir / f"{filename}.tmp"
    expected_sha = spec["sha256"].lower()
    urls = build_candidate_urls(filename, spec, base_url=base_url)
    errors: list[str] = []

    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SmartMed-Model-Downloader/2.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                h = hashlib.sha256()
                total = 0
                first = True
                with tmp_path.open("wb") as out:
                    while True:
                        chunk = resp.read(1024 * 1024)
                        if not chunk:
                            break
                        if first:
                            first = False
                            if _is_html_payload(chunk):
                                raise RuntimeError(
                                    "收到 HTML 頁面而非 ONNX 模型檔（可能 Google Drive SmartMed_Models 尚未開啟連結共用權限）"
                                )
                        h.update(chunk)
                        out.write(chunk)
                        total += len(chunk)
            actual_sha = h.hexdigest().lower()
            if actual_sha != expected_sha:
                tmp_path.unlink(missing_ok=True)
                raise RuntimeError(f"SHA-256 不符（預期 {expected_sha[:12]}...，實得 {actual_sha[:12]}...）")
            os.replace(tmp_path, dest_path)
            return True, f"已下載並驗證 {filename}（{total / (1024 * 1024):.1f} MB）"
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, RuntimeError) as exc:
            tmp_path.unlink(missing_ok=True)
            errors.append(f"{url} -> {exc}")

    return False, (
        f"下載 {filename} 失敗：\n  - "
        + "\n  - ".join(errors)
        + f"\n若為權限問題，請確認 Google Drive 資料夾（{GDRIVE_FOLDER_URL}）已設為「知道連結者可檢視」，或手動下載後放入 {dest_dir}。"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and verify SmartMed 2.0 ONNX models.")
    parser.add_argument("--check", action="store_true", help="Only verify local models offline.")
    parser.add_argument("--manifest", action="store_true", help="Print machine-readable JSON manifest.")
    parser.add_argument("--include-legacy", action="store_true", help="Include legacy Phase 1 pill_detector.onnx.")
    parser.add_argument("--only", type=str, default=None, help="Comma-separated model filenames.")
    parser.add_argument("--force", action="store_true", help="Re-download even if local SHA-256 matches.")
    parser.add_argument("--base-url", type=str, default=None, help="Optional mirror URL prefix tried first.")
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR, help="Target models directory.")
    args = parser.parse_args(argv)

    if args.manifest:
        print(json.dumps(get_manifest_payload(args.models_dir), ensure_ascii=False, indent=2))
        return 0

    try:
        targets = select_targets(include_legacy=args.include_legacy, only=args.only)
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    checks = verify_local_models(targets, args.models_dir)
    if args.check:
        all_ok = True
        for name in targets:
            res = checks[name]
            if res["ok"]:
                print(f"[OK] {name} ({res['size'] / (1024 * 1024):.1f} MB, SHA-256 verified)")
            else:
                all_ok = False
                print(f"[FAIL] {name}: {res['status']} ({res['path']})")
        if not all_ok:
            print(f"提示：可執行 `python tools/download_models.py` 或手動自 Google Drive 下載：{GDRIVE_FOLDER_URL}")
        return 0 if all_ok else 1

    overall_ok = True
    for name in targets:
        if checks[name]["ok"] and not args.force:
            print(f"[SKIP] {name} 已存在且 SHA-256 驗證通過。")
            continue
        ok, msg = download_single_file(name, MODEL_MANIFEST[name], args.models_dir, base_url=args.base_url)
        if ok:
            print(f"[OK] {msg}")
        else:
            overall_ok = False
            print(f"[ERROR] {msg}", file=sys.stderr)
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
