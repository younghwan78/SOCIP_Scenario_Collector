# Design — scenario_collector

Camera recording scenario detection & `db_fixtures_modified` v2.2 YAML generation tool  
for Samsung Exynos S5E9965 (SM-S947B / Galaxy S25 Ultra).

---

## 1. 목표와 배경

카메라 레코딩 시나리오별로 ISP 파이프라인 설정을 정확히 기록하려면,
실제 보드에서 어떤 HW 경로가 활성화되었는지 측정해야 합니다.

기존 방식은 엔지니어가 수동으로 로그를 분석하고 YAML을 작성했는데:
- 로그 패턴 파악에 시간이 걸리고
- 실수가 발생하기 쉬우며
- 59가지 variant 전부를 일관성 있게 유지하기 어렵습니다.

`scenario_collector`는 이 과정을 자동화합니다.

---

## 2. 전체 아키텍처

### 2.1 컴포넌트 구조

```
scenario_collector/
│
├── collect.py              CLI 진입점 (6개 커맨드)
│
├── detection/              로그 → 타입 dataclass 변환
│   ├── __init__.py         결과 dataclass 정의
│   ├── reader.py           로그 소스 추상화 (ADB / 파일 / stdin)
│   ├── dvfs.py             DVFS 시나리오 파서 (1순위)
│   ├── hwmap.py            hw_map 비트마스크 파서 (2순위)
│   ├── mfc.py              MFC 코덱·해상도 파서 (3순위)
│   ├── mcsc.py             MCSC DMA 상태 파서
│   ├── dpu.py              DPU 컴포저 파서
│   └── ip_checker.py       ★ YAML 기반 확장형 IP 체크 러너
│
├── mapping/
│   ├── ip_checks.yaml      ★ IP별 감지 패턴 + 수동 명령어 정의
│   ├── dvfs_table.yaml     parse_scenario_nm → design_conditions (44 엔트리)
│   ├── hwmap_bits.yaml     SoC별 DEV_HW enum 비트 위치
│   └── matcher.py          신뢰도 기반 variant 매칭
│
├── generation/
│   ├── routing.py          design_conditions → routing_switch 계산
│   ├── builder.py          schema v2.2 YAML dict 생성
│   └── formatter.py        ruamel.yaml 직렬화
│
├── workflow/
│   ├── guided.py           시나리오 선택 → 앱 설정 안내 → 측정 → 비교
│   └── scenario_guide.yaml ★ 시나리오별 카메라 앱 설정 안내 텍스트
│
├── catalog/
│   ├── extract.py          db_fixtures_modified → 경량 카탈로그 생성
│   ├── recording_variants.yaml     (extract.py 실행으로 생성)
│   ├── pipeline_base.yaml          (extract.py 실행으로 생성)
│   └── pipeline_base_apv.yaml      (extract.py 실행으로 생성)
│
├── manual/
│   └── wizard.py           완전 수동 조건 입력 wizard
│
└── tests/
    ├── conftest.py
    ├── test_dvfs.py         14 케이스
    ├── test_hwmap.py        11 케이스
    ├── test_mfc.py          14 케이스
    ├── test_mcsc.py          7 케이스
    ├── test_dpu.py           7 케이스
    ├── test_ip_checker.py   12 케이스
    ├── test_matcher.py       9 케이스
    ├── test_routing.py      43 케이스
    └── test_builder.py      26 케이스
```

★ 표시: Python 코드 수정 없이 편집 가능한 설정 파일

### 2.2 데이터 흐름

```
[입력]
  ADB 연결 기기 / dmesg 파일 / 수동 입력
         │
         ▼
[감지 레이어]
  dvfs.py    ← [@][DVFS] static scenario(N)-[nm]
  hwmap.py   ← [@][N:---][HW]apply_setfile: hw_map (0xHEX)
  mfc.py     ← /sys/kernel/debug/mfc/mfc_info
  mcsc.py    ← [@][N:---][HW:MCSC0]set_wdma_format: output[N]
  dpu.py     ← /sys/kernel/debug/dri/0/state
         │
         ▼ DetectionSummary
[매칭 레이어]
  matcher.py  ← recording_variants.yaml (59개 카탈로그)
         │
         ▼ MatchResult (variant_id, confidence 0–1)
[생성 레이어]
  routing.py  → RoutingResult (disabled_nodes, disabled_edges, node_configs)
  builder.py  → schema v2.2 dict
  formatter.py → YAML 파일
         │
         ▼
[출력]
  output/<variant_id>.yaml  (db_fixtures_modified v2.2 compliant)
```

---

## 3. 감지 알고리즘

### 3.1 감지 우선순위

| 순위 | 소스 | 신뢰도 가중치 | 핵심 정보 |
|---|---|---|---|
| 1 | Pablo DVFS 로그 | +0.50 | 시나리오 종류 전반 |
| 2 | hw_map 비트마스크 | +0.15 | LME 실제 활성 여부 |
| 3 | MFC debug info | +0.10 × 2 | 코덱 + 해상도 확정 |
| 4 | MCSC DMA 상태 | (보조) | preview/video 경로 |
| 5 | DPU 상태 | (보조) | 디스플레이 컴포저 |

최종 신뢰도:
- ≥ 0.70 → 정상 출력
- 0.30–0.70 → 경고 포함 출력
- < 0.30 → 오류 종료 (interactive / manual 권고)

### 3.2 DVFS 시나리오 감지

**로그 패턴:**
```
[@][DVFS] static scenario(39)-[rear_single_video_uhd30_supersteady_]
```

- `dvfs_table.yaml` 44개 엔트리에서 `parse_scenario_nm` 조회
- 여러 줄 있으면 마지막 사용 (시나리오 전환 시퀀스 대응)
- `dvfs_sn` 변환: `nm.rstrip("_").upper()` → `"IS_DVFS_SN_" + result`

**dvfs_table.yaml 엔트리 구성 (44개):**

| 분류 | 수 |
|---|---|
| Rear single video (FHD/UHD/8K/HD + SuperSteady/SWVDIS/HF 조합) | 23 |
| Rear single SSM | 1 |
| Rear dual (dual_sync) | 4 |
| Front single video | 10 |
| PiP dual (dual_async) | 2 |
| Triple | 4 |

**resolution_ambiguous 플래그:**  
`rear_single_video_fhd30_supersteady_` SN은 FHD와 QHD 모두 사용.
→ MFC info 없으면 해상도 미확정 → 경고 기록.

### 3.3 hw_map 비트마스크 감지

**로그 패턴:**
```
[@][0:---][HW]apply_setfile: hw_map (0x28800854082)
```

S5E9965 주요 비트 (`is-hw.h` DEV_HW enum 순서):

| 비트 | IP | 역할 |
|---|---|---|
| 1 | 3AA0 | 3A 통계 |
| 7 | MCSC0 | 스케일러 |
| 14 | YPP | YUV Post Processing |
| **16** | **LME0** | **lme_active 판별 기준** |
| 18 | BYRP0 | Bayer Processing |
| 23 | RGBP0 | RGB Processing |
| **39** | **MTNR0** | 시간적 NR |
| 41 | MSNR | 공간적 NR |

> **주의**: S5E9965는 RGBP(bit 23)와 MTNR(bit 39) 사이에 MCFP/ORB/DLFE/YUVSC/MLSC 등 11개 IP가 추가되어 있습니다. 다른 Exynos SoC와 비트 위치가 다릅니다.

`hwmap_bits.yaml`에 SoC별로 정의되므로 새 SoC 추가 시 YAML만 편집하면 됩니다.

**lme_active 결정 규칙:**  
hwmap 있음 → bit 16 AND 결과 사용 (**DVFS보다 우선**)  
hwmap 없음 → dvfs_table `lme_active` 값 사용 + 경고

hwmap이 우선인 이유: DVFS는 OS가 요청한 상태, hw_map은 ISP 드라이버가 실제 HW에 적용한 상태이기 때문입니다.

### 3.4 MFC 정보

**파일:** `/sys/kernel/debug/mfc/mfc_info`  
**패턴:** `[CTX:0] HEVC Normal, YUV420, size: 3840x2160@30fps`

역할:
- QHD(2560×1440) vs FHD(1920×1080) 구분 — DVFS SN만으로 불가
- `rear_single_ssm_` 해상도·fps 확정 — DVFS에 없음
- APV 코덱 감지 → `pipeline_base_apv.yaml` 전환 트리거

---

## 4. 라우팅 규칙 엔진

`generation/routing.py` 의 `compute_routing(conditions)` 가 `design_conditions` dict를 받아
`RoutingResult(disabled_nodes, disabled_edges, node_configs, buffer_overrides)` 를 반환합니다.

### 4.1 레코딩 기본 파이프라인 (21-node)

```
sensor_rear ─┐
sensor_rear2 ┼──→ csispdp ──→ byrp ──→ rgbp ──→ yuvsc ──(M2M)──→ mtnr ──→ msnr ──→ yuvp ──→ mcsc
sensor_rear3 ┤         ↓                                    ↑          ↑
sensor_front ┘      n3aa               lme ─────────────────┘          │
                                       npu ────────────────────────────┘
                       ┌── mcsc ──→ gdc_m ──────────────────────────────→ dpu ──→ panel
                       │       └──→ eis ──→ gdc_m
                       │       └──→ eis ──→ gdc_o ──→ mfc_enc
                       └── mcsc ──→ gdc_o
```

### 4.2 센서 활성화 규칙

| sensor_place | camera_mode | 비활성화 노드 |
|---|---|---|
| rear | null (기본) | sensor_rear2, rear3, front |
| front | — | sensor_rear, rear2, rear3 |
| rear | dual_sync | sensor_rear3, front |
| rear | triple | sensor_front |
| rear_and_front | dual_async (PiP) | sensor_rear2, rear3 |

### 4.3 안정화 모드별 EIS/LME 경로

| stabilization | EIS | LME | mcsc→gdc 직접 경로 | lme.selected_mode |
|---|---|---|---|---|
| false / OIS | **비활성** | 비활성 | 활성 | — |
| SuperSteady | **비활성** | **활성** | 활성 | `SuperSteady` |
| SWVDIS | **활성** | **활성** | **비활성** (EIS 경유) | `Normal` |

SWVDIS 경로 (EIS 활성):
```
mcsc ──→ eis ──→ gdc_m ──→ dpu
             └──→ gdc_o ──→ mfc_enc
```

SuperSteady 경로 (EIS 비활성, LME가 모션 처리):
```
mcsc ──→ gdc_m ──→ dpu
     └──→ gdc_o ──→ mfc_enc
```

### 4.4 기타 규칙

| 조건 | 적용 사항 |
|---|---|
| fps ≥ 120 또는 is_ssm=true | sensor/mtnr/mfc_enc `.selected_mode = HighSpeed` |
| hdr = HDR10 / HDR10_PLUS | `GDC_O_MFC_BUF` bitdepth=10 (buffer_override) |
| isp_features = [HF] | `mtnr.hf_enabled = true` |
| codec = APV | `pipeline_base_apv.yaml` 로드, usecase_id 전환 |

---

## 5. 확장 가이드

모든 설정 파일은 Python 코드 수정 없이 편집 가능합니다.

### 5.1 새 DVFS 시나리오 추가

1. 커널 소스에서 `parse_scenario_nm` 문자열 확인:
   ```
   exynos/external-modules/camera/camera/include/v14_20_0/is-dvfs-config.h
   ```
2. `mapping/dvfs_table.yaml`에 엔트리 추가 (기존 포맷 참조)
3. 완료 — 코드 수정 불필요

### 5.2 IP 체크 패턴 수정 / 새 IP 추가

`mapping/ip_checks.yaml` 편집:

```yaml
my_new_ip:
  description: "새 IP 설명"
  source: dmesg          # dmesg | debugfs
  enabled: true
  pattern: '\[@\]\[MY_IP\].*value=(\d+)'
  capture_group: 1
  capture_field: my_value
  strategy: last         # last | first | all
  manual_fallback:
    commands:
      - "adb shell dmesg | grep 'MY_IP'"
    parse_hint: "숫자 값을 입력하세요"
```

### 5.3 새 SoC 지원 추가

1. `is-hw.h`에서 `DEV_HW_*` enum 순서 확인
2. `mapping/hwmap_bits.yaml`에 새 soc 섹션 추가
3. `config.yaml`의 `soc_name` 변경

### 5.4 카메라 앱 설정 안내 수정

`workflow/scenario_guide.yaml` 편집 — UI 변경 시 여기만 수정.

### 5.5 db_fixtures_modified 변경 후 카탈로그 갱신

```bash
python3 catalog/extract.py
```

### 5.6 변경 사항별 수정 파일 요약

| 변경 사항 | 수정 파일 | 코드 수정 |
|---|---|---|
| 새 DVFS 시나리오 | `mapping/dvfs_table.yaml` | 불필요 |
| IP 체크 패턴 수정 | `mapping/ip_checks.yaml` | 불필요 |
| 앱 설정 안내 텍스트 | `workflow/scenario_guide.yaml` | 불필요 |
| 새 SoC 비트 테이블 | `mapping/hwmap_bits.yaml` | 불필요 |
| 라우팅 규칙 변경 | `generation/routing.py` | 필요 |
| catalog 갱신 | `python3 catalog/extract.py` 실행 | 불필요 |

---

## 6. 테스트

```bash
cd scenario_collector
python3 -m pytest                                              # 143 테스트 전체
python3 -m pytest --cov=detection --cov=generation --cov=mapping  # coverage
python3 -m pytest tests/test_routing.py -v                    # 특정 모듈
```

### 테스트 구성 (143 케이스)

| 파일 | 케이스 | 핵심 검증 |
|---|---|---|
| `test_dvfs.py` | 14 | 44 엔트리 전수, SN 생성, 시나리오 전환(last), SSM/PiP/Triple |
| `test_hwmap.py` | 11 | bit 16=LME0 정확도 (bit 17≠LME0 포함), last 사용 |
| `test_mfc.py` | 14 | QHD/FHD 구분, 해상도 매핑(파라미터화), APV |
| `test_mcsc.py` | 7 | DMA 포트 조합, HWFC |
| `test_dpu.py` | 7 | NV12→DPU_DIRECT, >12 planes→GPU_FALLBACK |
| `test_ip_checker.py` | 12 | YAML 확장성 (커스텀 IP 런타임 추가 검증) |
| `test_matcher.py` | 9 | 신뢰도 누적, LME mismatch 경고, QHD 업그레이드 |
| `test_routing.py` | 43 | **전 시나리오 타입** — SuperSteady/SWVDIS/OIS/front/dual_sync/triple/PiP/HDR/HF/고속 |
| `test_builder.py` | 26 | schema v2.2 구조, variant_id 생성, severity 추정 |

### Coverage (핵심 모듈)

| 모듈 | Coverage |
|---|---|
| `routing.py` | 100% |
| `dvfs.py` | 100% |
| `hwmap.py` | 100% |
| `mcsc.py` | 100% |
| `detection/__init__.py` | 100% |
| `builder.py` | 92% |
| `matcher.py` | 94% |
| 전체 | 79% |

미커버 항목: ADB 실제 연결 경로(`reader.py`), manual wizard 대화 흐름, 파일 I/O(`formatter.py`) — 실기기 또는 대화형 환경 필요.

---

## 7. 주요 설계 결정

### 감지 패턴을 YAML로 분리한 이유
커널 드라이버 로그 포맷은 업데이트마다 바뀔 수 있습니다.
Python PR 없이 YAML 편집만으로 패턴을 수정할 수 있어야 유지보수가 현실적입니다.
사내 AI 모델이나 비개발자도 새 시나리오를 YAML로 추가할 수 있습니다.

### hwmap이 DVFS보다 lme_active 우선순위가 높은 이유
DVFS는 OS가 요청한 설정이고, hw_map은 ISP 드라이버가 실제 HW에 적용한 결과입니다.
DVFS 전환 지연이나 오류 복구 상황에서 둘이 다를 수 있으며,
파이프라인 모델은 실제 HW 상태 기준으로 기록해야 합니다.

### base + variants 구조를 유지하는 이유
59개 variant마다 21-node 전체 파이프라인을 반복하면 파일이 수만 줄이 됩니다.
`routing_switch`로 변경 사항만 기록하면 diff가 작고 명확해 코드 리뷰가 쉬워집니다.

### 신뢰도 0.30 미만에서 오류 종료하는 이유
DVFS 로그 없이 생성된 YAML은 라우팅이 틀릴 가능성이 높습니다.
잘못된 YAML을 조용히 생성하는 것보다 명시적 오류와 함께 수동 입력을 유도하는 것이 안전합니다.

---

## 8. 참조

| 항목 | 위치 |
|---|---|
| Pablo DVFS 시나리오 목록 | `exynos/external-modules/camera/camera/include/v14_20_0/is-dvfs-config.h` |
| DEV_HW enum (hw_map 비트) | `exynos/external-modules/camera/camera/include/is-hw.h:278` |
| ISP apply_setfile 로그 소스 | `exynos/external-modules/camera/camera/lib/is-hw-control.c:3491` |
| 감지 알고리즘 참조 문서 | `26.05.03 recording-scenario-detection.md` (커널 레포) |
| 사용법 | `README.md`, `CLAUDE.md` |
