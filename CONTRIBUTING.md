# 기여 방법

## 작업 흐름

수업에서 배운 GitHub flow를 따릅니다.

```sh
git checkout -b feature/<작업이름>
# 수정
git add <파일>
git commit -m "무엇을 왜 바꿨는지"
git push -u origin feature/<작업이름>
# GitHub에서 Pull Request → 리뷰 → main에 merge
```

- 커밋 전에 `python -m pytest`가 통과하는지 확인합니다.
- 사진 파일은 커밋하지 않습니다 (`.gitignore`가 막아 둠).

## 팀원별 작업 제안

팀원마다 커밋이 하나 이상 있어야 합니다. 겹치지 않게 하나씩 맡으면 됩니다.

| 작업 | 파일 | 내용 |
|---|---|---|
| 프롬프트 개선 | `src/outfit_matcher/classifier.py` | 세부 종류 정확도(47%) 올리기. 프롬프트를 여러 문장으로 앙상블하거나 문구 수정 후 `scripts/evaluate.py`로 비교 |
| 색 팔레트 보정 | `src/outfit_matcher/colors.py` | 팔레트 RGB 값 조정, 색 추가(예: 카멜, 민트) |
| 코디 규칙 추가 | `src/outfit_matcher/matcher.py` | 예: 상의-하의 밝기 대비, 신발-하의 색 맞춤, 날씨(기온) 규칙 |
| 옷장 데이터 추가 | `data/wardrobe.csv` | 본인 옷이나 예시 옷 추가 (개인정보 없이) |
| 문서 | `README.md` | 실행 화면, 발표용 설명 보강 |
| 테스트 | `tests/` | 새 규칙·함수에 테스트 추가 |
