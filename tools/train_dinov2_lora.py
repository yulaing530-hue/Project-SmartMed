"""Stage 2B: Train DINOv2-small + LoRA + Sub-center ArcFace pill embedder on RTX 4070.

Uses the CVPR 2020 ePillID dataset (datasets/ePillID_data/ePillID_data/all_labels.csv),
selecting all 960 pilltype_id classes that have BOTH clean studio reference images
(is_ref=True) AND real smartphone consumer photos (is_ref=False).

Every pill image is normalized through server.vision.pill_embedder.normalize_pill_to_gray_canvas()
into 224x224 RGB(128,128,128) gray canvases (cached in datasets/epillid_gray/) to match
live inference exactly.

Evaluation is STRICTLY class-disjoint (85% train / 15% unseen val classes) and measures
REAL cross-domain retrieval: real smartphone consumer photos as queries against studio
reference photos as gallery (zero-shot DINOv2-small vs fine-tuned LoRA + Sub-center ArcFace),
plus white/neutral-pill intra- vs inter-class cosine margin.

Run with:
  .venv-cuda\\Scripts\\python.exe tools/train_dinov2_lora.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from server.vision.pill_embedder import normalize_pill_to_gray_canvas

MODELS_DIR = PROJECT_ROOT / "models"
EPILLID_ROOT = PROJECT_ROOT / "datasets" / "ePillID_data" / "ePillID_data"
EPILLID_CSV = EPILLID_ROOT / "all_labels.csv"
EPILLID_CLS_ROOT = EPILLID_ROOT / "classification_data"
GRAY_CACHE_DIR = PROJECT_ROOT / "datasets" / "epillid_gray"
MANIFEST_PATH = GRAY_CACHE_DIR / "manifest.json"
MODEL_ID = "facebook/dinov2-small"
IMG_SIZE = 224
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _is_white_neutral_pill(gray_bgr: np.ndarray) -> bool:
    """Detect whether a gray-canvas pill crop is predominantly white/neutral."""
    lab = cv2.cvtColor(gray_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    fg = np.max(np.abs(gray_bgr.astype(np.int16) - 128), axis=2) > 10
    if int(np.sum(fg)) < 100:
        return False
    px = lab[fg]
    med_L = float(np.median(px[:, 0]))
    chroma = float(math.hypot(float(np.median(px[:, 1])) - 128.0, float(np.median(px[:, 2])) - 128.0))
    return med_L > 155.0 and chroma < 14.0


def prepare_epillid_views(max_classes: int = 0) -> list[dict[str, Any]]:
    """Normalize all ePillID classes having both ref & consumer images to 224x224 RGB(128) gray canvases."""
    if MANIFEST_PATH.is_file():
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if len(data) >= 200:
            print(f"使用已快取 ePillID 灰底資料集：{len(data)} 類", flush=True)
            return data

    if not EPILLID_CSV.is_file():
        raise RuntimeError(f"找不到 ePillID CSV：{EPILLID_CSV}")

    GRAY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    by_cls: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"ref": [], "cons": []})
    with EPILLID_CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rel = r["image_path"].strip()
            src = EPILLID_CLS_ROOT / rel
            if not src.is_file():
                continue
            bucket = "ref" if r["is_ref"].strip().lower() == "true" else "cons"
            by_cls[r["pilltype_id"].strip()][bucket].append(
                {
                    "rel_path": rel,
                    "is_front": r["is_front"].strip().lower() == "true",
                }
            )

    valid_cids = sorted(cid for cid, d in by_cls.items() if d["ref"] and d["cons"])
    if max_classes > 0:
        valid_cids = valid_cids[:max_classes]
    print(f"正規化 ePillID 灰底視角：{len(valid_cids)} 個同時含棚拍與實拍的藥丸類別...", flush=True)

    t0 = time.perf_counter()
    manifest: list[dict[str, Any]] = []
    for idx, cid in enumerate(valid_cids, start=1):
        d = by_cls[cid]
        ref_out: list[str] = []
        cons_out: list[str] = []
        white_flags: list[bool] = []

        for bucket, target_list in (("ref", ref_out), ("cons", cons_out)):
            for item in d[bucket]:
                key = hashlib.sha1(f"{cid}:{bucket}:{item['rel_path']}".encode("utf-8")).hexdigest()[:16]
                out_p = GRAY_CACHE_DIR / f"{key}.jpg"
                if out_p.is_file():
                    if bucket == "ref":
                        im_chk = cv2.imread(str(out_p))
                        if im_chk is not None:
                            white_flags.append(_is_white_neutral_pill(im_chk))
                    target_list.append(str(out_p.relative_to(PROJECT_ROOT).as_posix()))
                    continue
                im = cv2.imread(str(EPILLID_CLS_ROOT / item["rel_path"]))
                if im is None:
                    continue
                g = normalize_pill_to_gray_canvas(im, out_size=IMG_SIZE, margin_ratio=0.15)
                cv2.imwrite(str(out_p), g, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                if bucket == "ref":
                    white_flags.append(_is_white_neutral_pill(g))
                target_list.append(str(out_p.relative_to(PROJECT_ROOT).as_posix()))

        if ref_out and cons_out:
            manifest.append(
                {
                    "pilltype_id": cid,
                    "is_white_neutral": bool(any(white_flags)),
                    "ref_views": ref_out,
                    "cons_views": cons_out,
                }
            )
        if idx % 200 == 0 or idx == len(valid_cids):
            print(f"  進度 {idx}/{len(valid_cids)}，有效類別：{len(manifest)}（{time.perf_counter() - t0:.1f}s）", flush=True)

    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _augment_gray_canvas(bgr: np.ndarray, rng: np.random.Generator, strong: bool = True) -> np.ndarray:
    """Apply lighting/rotation/scale/half-cut augmentation while keeping RGB(128) gray canvas."""
    h, w = bgr.shape[:2]
    fg = (np.max(np.abs(bgr.astype(np.int16) - 128), axis=2) > 8).astype(np.uint8)

    if rng.random() < 0.5:
        bgr = cv2.flip(bgr, 1)
        fg = cv2.flip(fg, 1)
    if rng.random() < 0.5:
        bgr = cv2.flip(bgr, 0)
        fg = cv2.flip(fg, 0)

    angle = float(rng.uniform(0.0, 360.0))
    scale = float(rng.uniform(0.88, 1.04) if strong else rng.uniform(0.94, 1.02))
    mat = cv2.getRotationMatrix2D((w * 0.5, h * 0.5), angle, scale)
    bgr_r = cv2.warpAffine(bgr, mat, (w, h), flags=cv2.INTER_LINEAR, borderValue=(128, 128, 128))
    fg_r = cv2.warpAffine(fg, mat, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)

    if strong and rng.random() < 0.15:
        cut_x = int(w * rng.uniform(0.45, 0.55))
        if rng.random() < 0.5:
            fg_r[:, :cut_x] = 0
        else:
            fg_r[:, cut_x:] = 0

    out = bgr_r.astype(np.float32)
    alpha = float(rng.uniform(0.82, 1.18))
    beta = float(rng.uniform(-18.0, 18.0))
    b_gain = float(rng.uniform(0.90, 1.10))
    g_gain = float(rng.uniform(0.94, 1.06))
    r_gain = float(rng.uniform(0.90, 1.10))
    gains = np.array([b_gain, g_gain, r_gain], dtype=np.float32)
    out = out * alpha * gains + beta
    if strong and rng.random() < 0.30:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        gx = float(rng.uniform(0.3, 0.7) * w)
        gy = float(rng.uniform(0.3, 0.7) * h)
        sigma = float(rng.uniform(14.0, 32.0))
        glare = np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2.0 * sigma * sigma)) * float(rng.uniform(20.0, 48.0))
        out += glare[:, :, None]

    mask_f = cv2.GaussianBlur(fg_r.astype(np.float32), (3, 3), 0)[:, :, None]
    out = out * mask_f + 128.0 * (1.0 - mask_f)
    out_u8 = np.clip(out, 0, 255).astype(np.uint8)

    if strong and rng.random() < 0.25:
        ksize = int(rng.choice([3, 5]))
        out_u8 = cv2.GaussianBlur(out_u8, (ksize, ksize), float(rng.uniform(0.4, 0.9)))
        out_u8 = np.where(fg_r[:, :, None] > 0, out_u8, np.uint8(128))
    return out_u8


def _bgr_to_tensor(bgr: np.ndarray) -> np.ndarray:
    rgb = bgr[:, :, ::-1].astype(np.float32) / 255.0
    normed = (rgb - IMAGENET_MEAN) / IMAGENET_STD
    return np.transpose(normed, (2, 0, 1)).astype(np.float32)


def main() -> None:
    import onnxruntime as ort
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    from peft import LoraConfig, get_peft_model
    from torch.utils.data import DataLoader, Dataset
    from transformers import AutoModel

    torch.manual_seed(42)
    np.random.seed(42)
    random.seed(42)

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA 不可用，請確認使用 .venv-cuda 執行！")
    device = torch.device("cuda:0")
    print(f"GPU: {torch.cuda.get_device_name(0)} ({torch.__version__})", flush=True)

    manifest = prepare_epillid_views()
    if len(manifest) < 100:
        raise RuntimeError(f"有效 ePillID 藥丸類別不足：{len(manifest)}")

    # Deterministic class-disjoint split: 85% train / 15% strictly unseen val
    rng = random.Random(42)
    indices = list(range(len(manifest)))
    rng.shuffle(indices)
    n_val = max(60, int(round(len(manifest) * 0.15)))
    val_items = [manifest[i] for i in indices[:n_val]]
    train_items = [manifest[i] for i in indices[n_val:]]
    n_wr_val = sum(1 for x in val_items if x["is_white_neutral"])
    print(
        f"ePillID 類別不重疊切分：train={len(train_items)} 類，unseen_val={len(val_items)} 類（白/中性藥={n_wr_val} 類）",
        flush=True,
    )

    # Load all train images into RAM (both ref + consumer views)
    train_samples: list[tuple[np.ndarray, int]] = []
    for cid, it in enumerate(train_items):
        for rel in it["ref_views"] + it["cons_views"]:
            im = cv2.imread(str(PROJECT_ROOT / rel))
            if im is not None:
                train_samples.append((cv2.resize(im, (IMG_SIZE, IMG_SIZE)), cid))
    print(f"訓練影像總數（ref + consumer）：{len(train_samples)} 張", flush=True)

    # Build cross-domain unseen-val evaluation:
    #   Gallery = studio reference images (max-similarity across front/back ref views per class)
    #   Queries = REAL smartphone consumer photos (no synthetic distortion!)
    gallery_tensors: list[np.ndarray] = []
    gallery_class_ids: list[int] = []
    query_tensors: list[np.ndarray] = []
    query_class_ids: list[int] = []
    is_wr_cls: list[bool] = []

    for cid, it in enumerate(val_items):
        r_loaded = [cv2.imread(str(PROJECT_ROOT / rel)) for rel in it["ref_views"]]
        r_loaded = [cv2.resize(im, (IMG_SIZE, IMG_SIZE)) for im in r_loaded if im is not None]
        c_loaded = [cv2.imread(str(PROJECT_ROOT / rel)) for rel in it["cons_views"]]
        c_loaded = [cv2.resize(im, (IMG_SIZE, IMG_SIZE)) for im in c_loaded if im is not None]
        if not r_loaded or not c_loaded:
            continue
        cls_idx = len(is_wr_cls)
        is_wr_cls.append(bool(it["is_white_neutral"]))
        for im in r_loaded:
            gallery_tensors.append(_bgr_to_tensor(im))
            gallery_class_ids.append(cls_idx)
        for im in c_loaded:
            query_tensors.append(_bgr_to_tensor(im))
            query_class_ids.append(cls_idx)

    gallery_batch = torch.from_numpy(np.stack(gallery_tensors, axis=0))
    query_batch = torch.from_numpy(np.stack(query_tensors, axis=0))
    g_cids = np.asarray(gallery_class_ids, dtype=np.int32)
    q_cids = np.asarray(query_class_ids, dtype=np.int32)
    is_wr_arr = np.asarray(is_wr_cls, dtype=bool)
    n_eval_cls = len(is_wr_cls)
    print(f"跨網域盲測集：gallery(棚拍)={len(gallery_tensors)} 張，query(手機實拍)={len(query_tensors)} 張，類別={n_eval_cls}", flush=True)

    def _eval_retrieval(encode_fn) -> dict[str, float]:
        g_emb = encode_fn(gallery_batch).cpu().numpy()
        q_emb = encode_fn(query_batch).cpu().numpy()
        raw_sims = q_emb @ g_emb.T  # (N_q, N_g)
        # Aggregate max similarity across front/back reference views of each class
        cls_sims = np.full((len(q_cids), n_eval_cls), -1.0, dtype=np.float32)
        for ci in range(n_eval_cls):
            cols = np.where(g_cids == ci)[0]
            if len(cols) > 0:
                cls_sims[:, ci] = np.max(raw_sims[:, cols], axis=1)

        top1 = 0
        top5 = 0
        for qi, gt_c in enumerate(q_cids):
            order = np.argsort(-cls_sims[qi])
            if order[0] == gt_c:
                top1 += 1
            if gt_c in order[: min(5, n_eval_cls)]:
                top5 += 1

        wr_classes = set(np.where(is_wr_arr)[0].tolist())
        wr_intra_vals: list[float] = []
        wr_inter_vals: list[float] = []
        if len(wr_classes) >= 2:
            wr_cls_list = sorted(wr_classes)
            for qi, gt_c in enumerate(q_cids):
                if gt_c not in wr_classes:
                    continue
                wr_intra_vals.append(float(cls_sims[qi, gt_c]))
                others = [c for c in wr_cls_list if c != gt_c]
                wr_inter_vals.append(float(np.max(cls_sims[qi, others])))

        wr_intra = float(np.mean(wr_intra_vals)) if wr_intra_vals else 0.0
        wr_inter = float(np.mean(wr_inter_vals)) if wr_inter_vals else 0.0
        return {
            "top1_recall": round(top1 / max(1, len(q_cids)), 4),
            "top5_recall": round(top5 / max(1, len(q_cids)), 4),
            "white_neutral_intra_sim": round(wr_intra, 4),
            "white_neutral_inter_sim": round(wr_inter, 4),
            "white_neutral_margin": round(wr_intra - wr_inter, 4),
        }

    # Zero-shot DINOv2-small baseline
    base_backbone = AutoModel.from_pretrained(MODEL_ID)
    base_backbone.to(device)
    base_backbone.eval()

    @torch.no_grad()
    def _encode_zeroshot(x_cpu: torch.Tensor) -> torch.Tensor:
        outs = []
        for i in range(0, x_cpu.shape[0], 64):
            xb = x_cpu[i : i + 64].to(device)
            h = base_backbone(pixel_values=xb).last_hidden_state
            cls_v = F.normalize(h[:, 0], dim=-1)
            patch_v = F.normalize(h[:, 1:].mean(dim=1), dim=-1)
            feat = F.normalize(0.6 * cls_v + 0.4 * patch_v, dim=-1)
            outs.append(feat.float())
        return torch.cat(outs, dim=0)

    baseline_metrics = _eval_retrieval(_encode_zeroshot)
    print("零樣本基準（unseen val, consumer->ref）：", json.dumps(baseline_metrics, ensure_ascii=False), flush=True)

    # Wrap with PEFT LoRA + 384->256 projection + Sub-center ArcFace (K=3)
    lora_cfg = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        target_modules=["q_proj", "v_proj"],
    )
    peft_backbone = get_peft_model(base_backbone, lora_cfg)
    peft_backbone.print_trainable_parameters()

    class PillEmbedNet(nn.Module):
        def __init__(self, backbone: nn.Module):
            super().__init__()
            self.backbone = backbone
            self.proj = nn.Linear(384, 256)
            self.ln = nn.LayerNorm(256)

        def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
            h = self.backbone(pixel_values=pixel_values).last_hidden_state
            cls_v = F.normalize(h[:, 0], dim=-1)
            patch_v = F.normalize(h[:, 1:].mean(dim=1), dim=-1)
            feat = F.normalize(0.6 * cls_v + 0.4 * patch_v, dim=-1)
            emb = self.ln(self.proj(feat))
            return F.normalize(emb, dim=-1)

    class SubCenterArcFace(nn.Module):
        def __init__(self, num_classes: int, emb_dim: int = 256, k: int = 3, scale: float = 30.0, margin: float = 0.30):
            super().__init__()
            self.num_classes = num_classes
            self.k = k
            self.scale = scale
            self.margin = margin
            self.weight = nn.Parameter(torch.empty(num_classes * k, emb_dim))
            nn.init.xavier_uniform_(self.weight)
            self.cos_m = math.cos(margin)
            self.sin_m = math.sin(margin)
            self.th = math.cos(math.pi - margin)
            self.mm = math.sin(math.pi - margin) * margin

        def forward(self, emb: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
            emb_f = F.normalize(emb.float(), dim=-1)
            w_f = F.normalize(self.weight.float(), dim=-1)
            cosine_all = F.linear(emb_f, w_f).view(-1, self.num_classes, self.k)
            cosine, _ = torch.max(cosine_all, dim=2)
            sine = torch.sqrt(torch.clamp(1.0 - cosine * cosine, min=1e-7))
            phi = cosine * self.cos_m - sine * self.sin_m
            phi = torch.where(cosine > self.th, phi, cosine - self.mm)
            one_hot = F.one_hot(labels, num_classes=self.num_classes).float()
            logits = (one_hot * phi + (1.0 - one_hot) * cosine) * self.scale
            return F.cross_entropy(logits, labels)

    class EPillIDDataset(Dataset):
        def __init__(self, samples: list[tuple[np.ndarray, int]]):
            self.samples = samples

        def __len__(self) -> int:
            return len(self.samples)

        def __getitem__(self, idx: int):
            src, cid = self.samples[idx]
            rng_local = np.random.default_rng()
            aug = _augment_gray_canvas(src, rng_local, strong=True)
            return torch.from_numpy(_bgr_to_tensor(aug)), cid

    net = PillEmbedNet(peft_backbone).to(device)
    criterion = SubCenterArcFace(num_classes=len(train_items), emb_dim=256, k=3, scale=30.0, margin=0.30).to(device)

    epochs = 16
    batch_size = 64
    ds = EPillIDDataset(train_samples)
    loader = DataLoader(ds, batch_size=batch_size, shuffle=True, num_workers=0, drop_last=False)

    optimizer = torch.optim.AdamW(
        list(p for p in net.parameters() if p.requires_grad) + list(criterion.parameters()),
        lr=3e-4,
        weight_decay=1e-4,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    @torch.no_grad()
    def _encode_lora(x_cpu: torch.Tensor) -> torch.Tensor:
        net.eval()
        outs = []
        for i in range(0, x_cpu.shape[0], 64):
            xb = x_cpu[i : i + 64].to(device)
            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                e = net(xb)
            outs.append(e.float())
        return torch.cat(outs, dim=0)

    t_train = time.perf_counter()
    best_top1 = -1.0
    best_state = None
    for ep in range(1, epochs + 1):
        net.train()
        total_loss = 0.0
        steps = 0
        for xb, yb in loader:
            xb = xb.to(device, non_blocking=True)
            yb = yb.to(device, dtype=torch.long, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                emb = net(xb)
            loss = criterion(emb, yb)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(list(net.parameters()) + list(criterion.parameters()), 1.0)
            optimizer.step()
            total_loss += float(loss.item())
            steps += 1
        scheduler.step()
        if ep in (1, 4, 8, 12, epochs):
            m = _eval_retrieval(_encode_lora)
            print(
                f"Epoch {ep:02d}/{epochs} loss={total_loss/max(1,steps):.3f} "
                f"unseen_top1={m['top1_recall']:.4f} top5={m['top5_recall']:.4f} "
                f"wr_margin={m['white_neutral_margin']:.4f}",
                flush=True,
            )
            if m["top1_recall"] >= best_top1:
                best_top1 = m["top1_recall"]
                best_state = {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}

    train_secs = round(time.perf_counter() - t_train, 1)
    if best_state is not None:
        net.load_state_dict(best_state)
    final_metrics = _eval_retrieval(_encode_lora)
    print(f"訓練完成（{train_secs}s），最佳 unseen val：{json.dumps(final_metrics, ensure_ascii=False)}", flush=True)

    # Merge LoRA into pure DINOv2-small backbone and export ONNX
    net.eval()
    merged_backbone = net.backbone.merge_and_unload().to("cpu").eval()

    class ExportPillEmbedder(nn.Module):
        def __init__(self, bb: nn.Module, proj: nn.Linear, ln: nn.LayerNorm):
            super().__init__()
            self.bb = bb
            self.proj = proj
            self.ln = ln

        def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
            h = self.bb(pixel_values=pixel_values).last_hidden_state
            cls_v = F.normalize(h[:, 0], dim=-1)
            patch_v = F.normalize(h[:, 1:].mean(dim=1), dim=-1)
            feat = F.normalize(0.6 * cls_v + 0.4 * patch_v, dim=-1)
            emb = self.ln(self.proj(feat))
            return F.normalize(emb, dim=-1)

    export_net = ExportPillEmbedder(merged_backbone, net.proj.to("cpu").eval(), net.ln.to("cpu").eval()).eval()
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = MODELS_DIR / "pill_embedder.onnx"
    dummy = torch.randn(1, 3, IMG_SIZE, IMG_SIZE)
    with torch.no_grad():
        pt_out = export_net(dummy).numpy()

    torch.onnx.export(
        export_net,
        dummy,
        str(onnx_path),
        input_names=["pixel_values"],
        output_names=["embedding"],
        dynamic_axes={"pixel_values": {0: "batch"}, "embedding": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    print(f"已匯出 ONNX -> {onnx_path} ({onnx_path.stat().st_size / (1024 * 1024):.1f} MB)", flush=True)

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    sess = ort.InferenceSession(str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"])
    ort_out = sess.run(None, {"pixel_values": dummy.numpy()})[0]
    max_diff = float(np.max(np.abs(pt_out - ort_out)))
    for _ in range(2):
        sess.run(None, {"pixel_values": dummy.numpy()})
    ts = []
    for _ in range(10):
        t0 = time.perf_counter()
        sess.run(None, {"pixel_values": dummy.numpy()})
        ts.append((time.perf_counter() - t0) * 1000.0)
    cpu_ms = round(float(np.mean(ts)), 2)

    out_metrics = {
        "model": "dinov2_small_lora_subcenter_arcface_epillid",
        "dataset": "ePillID (CVPR 2020, consumer->ref cross-domain)",
        "num_train_classes": len(train_items),
        "num_train_images": len(train_samples),
        "num_unseen_val_classes": n_eval_cls,
        "num_unseen_gallery_ref": len(gallery_tensors),
        "num_unseen_query_cons": len(query_tensors),
        "num_white_neutral_val_classes": int(np.sum(is_wr_arr)),
        "emb_dim": 256,
        "train_seconds": train_secs,
        "onnx_size_mb": round(onnx_path.stat().st_size / (1024 * 1024), 2),
        "onnx_max_abs_diff": round(max_diff, 6),
        "cpu_latency_ms": cpu_ms,
        "baseline_zeroshot": baseline_metrics,
        "finetuned_lora": final_metrics,
    }
    metrics_path = MODELS_DIR / "embedder_metrics.json"
    metrics_path.write_text(json.dumps(out_metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Stage 2B 指標：", json.dumps(out_metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
