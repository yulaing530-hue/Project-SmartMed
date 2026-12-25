# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

delegated: standalone interactive mobile-viewport HTML/CSS/JS prototype (390px viewport, zero build) so the user can inspect and interact in the browser before porting to Android XML.

## Users

- **Primary**: Taiwan 65+ elderly users managing daily chronic prescriptions across multiple hospitals and clinics (often dealing with presbyopia, reduced contrast sensitivity, lower touch precision, and unfamiliarity with complex digital interfaces).
- **Secondary**: Family caregivers who occasionally help configure profiles/allergies and monitor daily adherence remotely via web, plus community pharmacists reviewing safety alerts.

## Product Purpose

Help elderly users take the right pills at the right time independently and safely—catching cross-hospital duplicates, drug allergies, interactions, and pill-counting errors before swallowing—while keeping family caregivers informed in real time.

## Positioning

100% local, offline-first deterministic clinical architecture (zero PII leaving the device, zero LLM hallucination, millisecond traceable clinical evidence):
- 2D deskewed prescription OCR with honest `needs_review` flagging on uncertain fields.
- Four-layer deterministic clinical safety engine: L4 personal allergy blocker (with mandatory second confirmation), L1 cross-hospital duplicate & daily hepatotoxicity cap (e.g. paracetamol > 3,000 mg), L2 drug-drug interactions with pharmacist consultation scripts, and L3 AGS 2023 Beers Criteria & anticholinergic burden (ACB) fall/drowsiness alerts.
- Closed-Set pill verification (OpenCV Watershed pill counting + personal reference photo + LASA look-alike imprint warning).

## Operating Context

- Daily morning, noon, evening, and bedtime dosing routines at home.
- Scanning newly dispensed hospital or clinic medicine bags (`藥袋`) and checking safety alerts.
- Photographing pills on a table right before swallowing to verify count and appearance.
- Generating a 6-digit timed pairing code for family caregivers to connect on the web dashboard.
- Target production platform is an Android app (`App/`); this prototype previews the mobile interface in the browser before Android XML implementation.

## Capabilities and Constraints

- **5 core mobile views**: 今日用藥首頁 (Today's schedule, mark taken, on-demand Mandarin TTS readout, scan/verify entry), 掃描藥袋與四層安全警示 (OCR review + 4-layer safety alerts), 吃藥前拍藥丸核對 (annotated pill count/appearance check + LASA imprint check + reference photo enrollment), 我的藥箱與藥品詳情 (active cross-hospital prescriptions & history), 設定與家屬配對 (accessibility controls, reminders, 6-digit pairing code, age & allergy profile).
- **Language & Terminology**: Taiwan Traditional Chinese (`繁體中文`) with everyday Taiwan medical terms (`顆` / `錠`, `飯前` / `飯後`, `藥袋`, `藥丸刻字`).
- **Strict Constraints**: Zero emojis anywhere in the UI; never rely on color alone to convey status (always pair with explicit text label and icon); zero ellipsis truncation on drug names, dosages, pill counts, or safety alerts.

## Brand Commitments

- **Product Name**: 智藥管家（SmartMed 2.0）
- **Voice**: Patient, plain-spoken, reassuring community pharmacist—clear and firm on safety risks without fear-mongering jargon.

## Product Principles

1. **Safety-First Hierarchy**: Critical allergy blockers always surface at the top above editable OCR fields, with safe exit as the primary action and override gated behind secondary weight + second confirmation.
2. **Low Cognitive Load**: Show only essential dosing info on cards by default; tuck imprints, full safety rationales, pharmacist scripts, and pairing countdowns behind progressive disclosure.
3. **Multi-Sensory Dual Coding**: Every status and risk tier combines distinct visual structure, clear iconography, plain Traditional Chinese label, and optional Mandarin TTS readout.
4. **Honest Uncertainty**: Flag uncertain OCR fields (`辨識待確認`) and cluttered pill photos (`請重拍`) instead of guessing.

## Accessibility & Inclusion

- Designed for 65+ readers with presbyopia and reduced dexterity: generous touch targets, high readability, and a dedicated High-Contrast (WCAG AAA) mode plus Font-Size Enlargement (`+25%` / Android `font_scale=1.3`) where multi-column controls automatically stack vertically without clipping.
