# Outfit Matcher 👕👖

내 옷장을 등록해 두면 **계절·상황에 맞는 코디를 추천**하고, **옷 사진이나 쇼핑몰 장바구니로 옷을 자동 등록**하고, **새 옷 사이즈를 골라 주는** 웹사이트입니다.
오픈소스 AI 모델(CLIP, Qwen)을 각자 컴퓨터에서 돌립니다. API 키나 비용이 필요 없습니다.
2026-2학기 가천대학교 오픈소스SW 텀프로젝트.

```sh
pip install -r requirements.txt
cd src
python -m outfit_matcher.web      # http://127.0.0.1:5000
```

## 무엇을 하나

| 웹 메뉴 | 기능 | 쓰는 오픈소스 |
|---|---|---|
| 내 옷장 | 사용자별 옷 목록 (사람마다 따로 저장) | SQLite |
| 옷 추가 (AI) | 사진을 올리면 종류·색 자동 판별 | OpenCV, CLIP |
| 쇼핑몰 가져오기 | 장바구니·주문내역 페이지 소스를 붙여 넣으면 옷을 골라 등록 | Python `html.parser`, OpenCV, CLIP |
| 코디 추천 | 계절별 추천, 특정 옷 고정, "오늘 입음" 기록 | 규칙 엔진 |
| AI 스타일리스트 | "내일 소개팅인데 뭐 입지?" → 옷장 안에서 골라 설명 | Qwen2.5 (LLM) |
| 사이즈 추천 | 쇼핑몰 실측표를 내 기준 옷과 비교 | 규칙 엔진 |
| 기준 옷 / 취향 | 사람마다 다른 사이즈 기준·색 규칙 설정 | SQLite |

명령줄 도구(`python -m outfit_matcher recommend|check|analyze|size`)도 있습니다.

## 사용한 오픈소스

| 이름 | 용도 | 라이선스 |
|---|---|---|
| [OpenCV](https://github.com/opencv/opencv) | 배경 분리(GrabCut), 색 군집(K-means), Lab 색 공간 변환 | Apache 2.0 |
| [CLIP ViT-B/32](https://huggingface.co/openai/clip-vit-base-patch32) | 학습 없이 사진과 문장을 비교하는 zero-shot 분류 | MIT |
| [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) | 스타일리스트 설명 생성 (LLM) | Apache 2.0 |
| [Transformers](https://github.com/huggingface/transformers) | 모델 불러오기·추론 | Apache 2.0 |
| [Flask](https://github.com/pallets/flask) | 웹사이트 | BSD-3-Clause |
| [SQLite](https://sqlite.org) (Python `sqlite3`) | 사용자별 데이터 저장 | Public Domain |
| [PyTorch](https://github.com/pytorch/pytorch) | 모델 추론 | BSD-3-Clause |
| [NumPy](https://github.com/numpy/numpy), [Pillow](https://github.com/python-pillow/Pillow) | 배열·이미지 처리 | BSD / MIT-CMU |

## 설치

```sh
git clone <this repo>
cd outfit-matcher
pip install -r requirements.txt
```

### AI 모델은 저장소에 없습니다

모델 파일은 크기 때문에 GitHub에 올리지 않습니다. 코드에는 모델 **이름**만 있고, 처음 쓸 때 `transformers`가 Hugging Face Hub에서 내려받아 `~/.cache/huggingface`에 저장합니다.

| 모델 | 크기 | 언제 받나 |
|---|---|---|
| `openai/clip-vit-base-patch32` | 약 600MB | 처음 사진 분석할 때 |
| `Qwen/Qwen2.5-1.5B-Instruct` | 약 3GB | 처음 AI 스타일리스트 쓸 때 |

미리 받아 두려면 `python scripts/download_models.py`. 다른 LLM을 쓰려면 환경변수 `OUTFIT_LLM`에 모델 이름을 넣습니다 (예: `Qwen/Qwen2.5-0.5B-Instruct`는 더 빠르지만 한국어가 약함).
GPU 없이 CPU로 돌리면 스타일리스트 답 하나에 1분 정도 걸립니다. 그동안 화면에는 규칙 엔진 결과가 먼저 나옵니다.

## 사용법

명령은 `src` 폴더에서 실행합니다.

```sh
cd src

# 겨울 코디 5개 추천
python -m outfit_matcher recommend --season winter

# 네이비 코트(O02)를 입는다고 정하고 추천
python -m outfit_matcher recommend --season winter --outer O02 --limit 3

# 내가 고른 조합이 규칙에 맞는지 점검
python -m outfit_matcher check O02 T02 B01 S01 --season winter

# 옷 사진 분석
python -m outfit_matcher analyze ../my_photo.jpg

# 상품 사이즈표를 내 기준 옷과 비교해 사이즈 추천
python -m outfit_matcher size ../data/example_chart.csv --kind knit
```

실행 예:

```
$ python -m outfit_matcher recommend --season winter --outer O02 --limit 1
1. 점수 3.0  (유채색: blue)
   - [outer ] O02 네이비 울 캐시미어 레더 피코트
   - [top   ] T01 화이트 세미 오버핏 모크넥 니트
   - [bottom] B03 그레이 더블턱 와이드 슬랙스
   - [shoes ] S01 블랙 1461 3홀
   이유: 포인트 색 하나 / 격식 수준이 고름 / 명암 대비

$ python -m outfit_matcher check O02 T02 B01 S01 --season winter
...
규칙 위반: 유채색 3개(blue, brown, olive) > 2
```

## 동작 원리

### 1. 옷장 데이터 (`data/wardrobe.csv`)

| 열 | 설명 |
|---|---|
| `id` | 아우터 `O`, 상의 `T`, 하의 `B`, 신발 `S`, 액세서리 `A` + 번호 |
| `category` | `outer` `top` `bottom` `shoes` `accessory` |
| `subcategory` | `coat` `knit` `jeans` `derby` … |
| `color` | `colors.py`의 팔레트 이름 (`black`, `navy`, `olive` …) |
| `season` | `spring;fall;winter` 처럼 `;`로 연결 |

### 2. 코디 규칙 (`matcher.py`)

반드시 지키는 규칙. 하나라도 어기면 후보에서 뺍니다.
- 한 코디에 **유채색은 2가지까지**. 블랙·화이트·그레이·차콜은 색으로 세지 않음. 네이비와 진청처럼 비슷한 색은 한 가지로 셈.
- 겨울에 흰색 계열 하의 금지, 추운 계절 반바지 금지.
- 하이넥 무스탕·코트 안에 후드티 금지.

점수 규칙. 높은 순으로 보여줍니다.
- 포인트 색 1개 +1.5, 모노톤 +1.0
- 아우터·상의·하의·신발의 격식 수준(캐주얼~포멀)이 고르면 +1.0, 차이가 크면 −0.5
- 밝은 옷과 어두운 옷이 섞여 명암 대비가 있으면 +0.5
- 브라운 상의 + 베이지 하의처럼 탁한 톤온톤 −1.5

### 3. 사진 분석 (`colors.py`, `classifier.py`, `analyze.py`)

```
사진 ─┬─ OpenCV GrabCut: 가운데 옷만 남기고 배경 제거
      │   └─ K-means(k=3): 옷 픽셀을 색 3개로 묶고 비율 계산
      │       └─ Lab 거리로 팔레트 색마다 점수
      │
      └─ CLIP zero-shot
          ├─ "a photo of pants" vs "a photo of shoes" … → 종류
          ├─ "a photo of a pair of denim jeans" …      → 세부 종류
          └─ "a photo of navy blue coat" …              → 색 점수

최종 색 = OpenCV 점수 × CLIP 점수 (둘이 같이 동의하는 색)
```

OpenCV만 쓰면 조명 때문에 네이비가 블랙으로, 올리브가 토프로 나옵니다.
CLIP만 쓰면 배경이나 모델이 입은 다른 옷에 끌려갑니다.
그래서 두 점수를 곱해서 둘 다 그럴듯하다고 보는 색을 고릅니다.

### 정확도

옷장 아이템 51개의 쇼핑몰 사진으로 측정했습니다 (`scripts/evaluate.py`). 사진은 저작권 때문에 저장소에 넣지 않았습니다.

| 항목 | 정확도 |
|---|---|
| 종류 (outer/top/bottom/shoes/accessory) | 86.3% |
| 세부 종류 (coat, jeans …) | 47.1% |
| 색 (정확히 일치) | 52.9% |
| 색 (같은 계열: 네이비≈진청, 그레이≈차콜) | 66.7% |

세부 종류에서는 긴팔티를 크롭 긴팔티로, 청바지를 치노로 잘못 보는 경우가 많았습니다. 프롬프트를 개선하거나 의류 전용 모델로 바꾸면 나아질 여지가 있습니다.

### 4. 사이즈 추천 (`sizing.py`)

키·몸무게 같은 신체 치수 대신 **이미 잘 맞는 옷(기준 옷)의 실측**과 새 상품의 사이즈표를 비교합니다.
쇼핑몰 실측표(단면, cm)를 그대로 쓸 수 있고, 몸을 재지 않아도 됩니다.

- 기준 옷은 종류별로 하나씩: `outer` `coat` `knit` `hoodie` `zipup` `sweatshirt` `tshirt` `shirt` `pants`
- 상의: 어깨·가슴은 기준보다 **넓은 건 괜찮고 좁으면 감점**(오버핏 기준). 총장은 스타일 차이가 커서 가중치를 낮게 둠.
- 소매: 쇼핑몰 소매 길이는 어깨 봉제선부터 재므로 `손목 위치 = 어깨 ÷ 2 + 소매`로 비교. 기준보다 길면 감점.
  `wrist_max`로 "이 정도까지는 괜찮다"는 상한을 줄 수 있고, 시보리(고무단) 소매는 `ribbed_cuff=yes`로 여유를 더 줌.
- 하의: 허리·밑위는 몸에 닿으므로 기준과 가까워야 하고, 허벅지·엉덩이·밑단은 넓은 쪽을 허용.
- 벌점이 가장 낮은 사이즈를 추천하고, 항목별 차이를 같이 보여줍니다.

```
$ python -m outfit_matcher size chart.csv --kind coat
기준 옷: 예시 울 코트 M

[추천] M  (벌점 0.0)
   어깨      52.0  기준 대비  +2.0  OK
   가슴      60.0  기준 대비  +0.0  OK
   총장     108.0  기준 대비  +0.0  OK
   손목위치    86.0  기준 대비  -1.0  OK
```

**내 실측은 저장소에 올리지 않습니다.** `data/measurements.example.csv`를 `data/measurements.csv`로 복사해 내 옷 실측으로 바꾸면 그 파일을 쓰고, 이 파일은 `.gitignore`에 들어 있어 커밋되지 않습니다.

### 5. AI 스타일리스트 (`stylist.py`)

LLM이 혼자 코디를 고르면 옷장에 없는 옷을 지어낼 수 있습니다. 그래서 역할을 나눴습니다.

1. 요청 해석: "소개팅", "등교", "겨울", 색 이름, 옷 코드(O02) 같은 단어로 계절·분위기·고정할 옷을 찾음 (키워드, 결과가 항상 같음)
2. 후보 생성: 규칙 엔진이 **내 옷장 안에서만** 상위 3개를 고름. 분위기에 따라 격식 점수 가감
3. LLM: 후보 3개 중 하나를 고르고 이유를 한국어로 설명. 모델을 못 쓰면 규칙 결과로 대신 답함

### 6. 쇼핑몰 가져오기 (`shop_import.py`)

로그인한 상태의 장바구니·주문내역 페이지 소스를 붙여 넣으면:

1. 상품 후보 찾기: JSON-LD, 페이지에 들어 있는 JSON(`__NEXT_DATA__` 등), 상품 링크, 이미지 alt 글자
2. 상품명·옵션에서 종류·색 추측 (한국어·영어 키워드 사전: "니트", "슬랙스", "네이비", "생지" …)
3. 색을 모르면 상품 사진(공개 이미지 주소)만 내려받아 OpenCV + CLIP으로 판단
4. 화면에서 확인·수정 후 체크한 것만 등록

로그인 정보나 쿠키는 어디에도 보내지 않습니다.

## 폴더 구조

```
outfit-matcher/
├─ data/wardrobe.csv        옷장 데이터
├─ data/measurements.example.csv  기준 옷 실측 예시 (내 실측은 measurements.csv, git 제외)
├─ data/example_chart.csv   사이즈표 예시
├─ src/outfit_matcher/
│  ├─ colors.py             팔레트, OpenCV 색 추출
│  ├─ classifier.py         CLIP zero-shot 분류
│  ├─ analyze.py            OpenCV + CLIP 결합
│  ├─ wardrobe.py           CSV 읽기·필터
│  ├─ matcher.py            코디 규칙·점수·추천
│  ├─ sizing.py             기준 옷 대비 사이즈 추천
│  ├─ db.py                 사용자별 SQLite 저장
│  ├─ stylist.py            LLM 스타일리스트
│  ├─ shop_import.py        쇼핑몰 페이지에서 옷 추출
│  ├─ cli.py                명령줄 인터페이스
│  └─ web/                  Flask 웹사이트 (app.py, templates/, static/)
├─ scripts/evaluate.py      사진 분석 정확도 측정
├─ scripts/download_models.py  모델 미리 받기
└─ tests/                   pytest
```

## 테스트

```sh
pip install pytest
python -m pytest
```

## 개인정보

- 저장소에는 옷 정보(종류·브랜드·색·계절)만 넣었습니다.
- 개인 실측(`data/measurements.csv`)은 `.gitignore`로 제외했고, 저장소에는 예시 값만 있습니다.
- 사진은 `.gitignore`로 막아 두었습니다. 사진 분석은 각자 컴퓨터에서 돌리세요.
- 웹사이트 데이터(`instance/`: DB, 올린 사진)도 커밋되지 않습니다.

## 팀

[CONTRIBUTING.md](CONTRIBUTING.md) 참고.

## License

[MIT](LICENSE)
