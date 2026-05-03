# CLAUDE.md — scenario_collector

> **AI-agnostic 설계 원칙**: 이 도구의 모든 판단 로직은 Python 코드와 YAML 파일에 명시되어 있습니다.
> AI 어시스턴트(Claude, 사내 AI 등)는 이 문서를 읽고 사용자에게 명령어를 안내하는 역할만 합니다.
> AI가 없어도 이 문서와 도구만으로 동일한 결과를 얻을 수 있습니다.

---

## 목적

보드 dmesg / sysfs 로그에서 카메라 레코딩 시나리오를 감지하고,
`db_fixtures_modified` schema v2.2 형식의 YAML을 생성하는 Python CLI 도구.

- SoC: Samsung Exynos S5E9965 (SM-S947B / Galaxy S25 Ultra)
- 커널: Linux 6.12 (Kleaf/Bazel 빌드)
- 의존성: Python 3.10+, `click>=8.1`, `ruamel.yaml>=0.18`, `pyyaml`

---

## 설치 및 초기화

```bash
cd scenario_collector
pip install -r requirements.txt

# 카탈로그 생성 (최초 1회, db_fixtures_modified 변경 시 재실행)
python3 catalog/extract.py
```

---

## 커맨드 참조

### `guided` — 시나리오 선택 → 앱 설정 안내 → 측정 → YAML 생성 [권장]

```bash
# ADB 연결 기기에서 자동 수집
python3 collect.py guided --source adb [--serial SERIAL]

# 저장된 로그 파일 사용
python3 collect.py guided --source file \
  --dmesg logs/dmesg.txt --mfc-info logs/mfc_info.txt

# ADB 없는 환경 — 완전 수동 입력
python3 collect.py guided --source manual
```

**실행 흐름:**
```
1. 시나리오 목록 표시 (59개)
   → 번호 입력으로 선택

2. 앱 설정 안내 출력
   → "설정(⚙) → 동영상 화질 → 4K UHD" 등 단계별 지침

3. 사용자: 녹화 시작 후 Enter

4. 자동 수집 (dmesg + /sys/kernel/debug/mfc/mfc_info + DRI state)
   ADB 실패 시 → 수동 입력 fallback 자동 전환

5. Expected vs Detected 비교 표 출력

6. YAML 생성 → output/<variant_id>.yaml
```

---

### `auto` — 현재 실행 중인 시나리오를 로그에서 자동 감지

```bash
python3 collect.py auto --source adb [--serial SERIAL] [--output out.yaml]
python3 collect.py auto --dmesg logs/dmesg.txt --mfc-info logs/mfc_info.txt
```

---

### `manual` — 조건을 직접 입력하는 wizard

```bash
python3 collect.py manual [--output output/manual.yaml]
```

ADB·로그 파일 없이 조건을 직접 입력해 YAML을 생성합니다.

---

### `interactive` — 자동 감지 후 대화형 확인/수정

```bash
python3 collect.py interactive --dmesg logs/dmesg.txt
```

---

### `show-checks` — 각 IP 수동 측정 명령어 출력

```bash
python3 collect.py show-checks           # 모든 IP
python3 collect.py show-checks --ip dvfs
python3 collect.py show-checks --ip hwmap
python3 collect.py show-checks --ip mfc
```

---

### `list` — 알려진 variant 목록

```bash
python3 collect.py list
python3 collect.py list --sensor rear --resolution UHD
```

---

## 수동 측정 완전 fallback (ADB 없는 환경)

### 1. DVFS 시나리오 확인
```bash
adb shell dmesg | grep -E '\[DVFS\].*static scenario' | tail -5
```
출력 예: `[@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]`
→ 대괄호 내 문자열을 `mapping/dvfs_table.yaml`에서 조회

### 2. hw_map 확인 (LME 활성 여부)
```bash
adb shell dmesg | grep 'apply_setfile: hw_map' | tail -1
```
출력 예: `[@][0:---][HW]apply_setfile: hw_map (0x28800854082)`
→ bit 16 = `0x10000` 마스크 AND → LME 활성 여부

### 3. MFC 코덱/해상도 확인
```bash
adb shell cat /sys/kernel/debug/mfc/mfc_info
```
출력 예: `[CTX:0] HEVC Normal, YUV420, size: 3840x2160@30fps`
→ codec=HEVC_ENC, resolution=UHD, fps=30

### 4. 모든 수동 명령 일괄 확인
```bash
python3 collect.py show-checks
```

---

## 디렉토리 구조

```
scenario_collector/
├── collect.py              CLI 진입점 (6개 커맨드)
├── config.yaml             런타임 설정 (경로, soc_name, 모든 YAML 경로)
├── requirements.txt
│
├── detection/
│   ├── __init__.py         dataclass 정의 (DvfsResult, HwmapResult, …)
│   ├── reader.py           DmesgReader (file/adb/stdin), DebugFsReader
│   ├── ip_checker.py       ★ 확장 가능한 IP 체크 러너 (ip_checks.yaml 기반)
│   ├── dvfs.py             DVFS 로그 파서
│   ├── hwmap.py            hw_map 비트마스크 파서
│   ├── mfc.py              MFC info 파서
│   ├── mcsc.py             MCSC DMA 상태 파서
│   └── dpu.py              DPU 상태 파서
│
├── mapping/
│   ├── ip_checks.yaml      ★ IP 체크 설정 (패턴, sysfs 경로, 수동 명령)
│   ├── dvfs_table.yaml     parse_scenario_nm → design_conditions (44 엔트리)
│   ├── hwmap_bits.yaml     soc_name → {비트위치: IP명}
│   └── matcher.py          신뢰도 기반 variant 매칭
│
├── workflow/
│   ├── guided.py           GuidedSession: 시나리오 선택 → 측정 → 비교
│   └── scenario_guide.yaml ★ 시나리오별 앱 설정 안내 텍스트
│
├── generation/
│   ├── routing.py          라우팅 규칙 엔진 (disabled_nodes/edges 계산)
│   ├── builder.py          db_fixtures_modified v2.2 YAML dict 생성
│   └── formatter.py        ruamel.yaml 직렬화
│
├── catalog/
│   ├── extract.py          db_fixtures_modified → 경량 카탈로그 생성 스크립트
│   ├── recording_variants.yaml     (자동 생성)
│   ├── pipeline_base.yaml          (자동 생성)
│   └── pipeline_base_apv.yaml      (자동 생성)
│
├── manual/
│   └── wizard.py           ManualWizard: 완전 수동 조건 입력
│
└── output/                 생성된 YAML 저장 위치
```

★ 표시 파일은 코드 변경 없이 수정 가능한 설정 파일

---

## 확장 방법

### IP 체크 추가 / 수정
`mapping/ip_checks.yaml`만 편집합니다. Python 코드 수정 불필요.

```yaml
# 새 IP 추가 예시
my_new_ip:
  description: "새 IP 설명"
  source: dmesg          # 또는 debugfs
  enabled: true
  pattern: '\[@\]\[MY_IP\].*value=(\d+)'
  capture_group: 1
  capture_field: my_value
  strategy: last
  manual_fallback:
    commands:
      - "adb shell dmesg | grep 'MY_IP'"
    parse_hint: "숫자 값을 입력하세요"
```

### 새 DVFS 시나리오 추가
1. `exynos/external-modules/camera/camera/include/v14_20_0/is-dvfs-config.h`에서
   `parse_scenario_nm` 문자열 확인
2. `mapping/dvfs_table.yaml`에 엔트리 추가 (기존 포맷 그대로)
3. 변경 완료 — 코드 수정 불필요

### 새 SoC 추가
1. `exynos/.../is-hw.h`에서 `DEV_HW_*` enum 순서 확인
2. `mapping/hwmap_bits.yaml`에 새 soc 섹션 추가
3. `config.yaml`의 `soc_name` 변경

### 앱 설정 안내 텍스트 수정
`workflow/scenario_guide.yaml`만 편집합니다.

### 카탈로그 갱신 (db_fixtures_modified 변경 후)
```bash
python3 catalog/extract.py
```

---

## 감지 로직 결정 트리

```
dmesg 로그 확보?
  ├── YES → DVFS 로그 있음?
  │          ├── YES → dvfs_table.yaml에서 conditions 추출 (신뢰도 +0.50)
  │          └── NO  → warning 기록, 수동 fallback 권고
  │
  │         hw_map 로그 있음?
  │          ├── YES → LME bit16 확인 → lme_active 확정 (신뢰도 +0.15)
  │          └── NO  → DVFS lme_active 값 사용 (warning)
  │
  │         MFC info 있음?
  │          ├── YES → codec/resolution 확정 (신뢰도 +0.10×2)
  │          └── NO  → resolution_ambiguous 시나리오 미해결 (warning)
  │
  └── NO  → guided --source manual 또는 manual 커맨드

신뢰도 ≥ 0.70 → YAML 출력
신뢰도 0.30–0.70 → YAML 출력 + 경고
신뢰도 < 0.30   → 오류 종료, interactive/manual 권고
```

---

## 신뢰도 가중치

| 항목 | 가중치 | 비고 |
|---|---|---|
| DVFS SN 정확 일치 | +0.50 | 가장 강한 신호 |
| hwmap LME 일치 | +0.15 | HW 실제 상태 기준 |
| MFC codec 일치 | +0.10 | |
| MFC 해상도 일치 | +0.10 | QHD/FHD 구분 |
| stabilization 일치 | +0.10 | |
| camera_mode 일치 | +0.05 | |

---

## 참조 파일

| 파일 | 용도 |
|---|---|
| `db_fixtures_modified/02_definition/uc-camera-recording.yaml` | 파이프라인 + 59개 variant 라우팅 |
| `db_fixtures_modified/02_definition/uc-camera-recording-apv.yaml` | APV 6-node 파이프라인 |
| `exynos/.../is-dvfs-config.h` | DVFS parse_scenario_nm 전체 목록 |
| `exynos/.../is-hw.h:278` | DEV_HW enum → hw_map 비트 위치 |
| `26.05.03 recording-scenario-detection.md` | 전체 감지 알고리즘 참조 문서 |
